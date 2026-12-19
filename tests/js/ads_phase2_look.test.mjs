// Plan section 25, step 3: one look, honest names and prices. The lines the pages say: the look every AI pass writes for,
// and the price of a press as the server counted it from the request (a cloud Direct sends the director skill too).
import test from "node:test";
import assert from "node:assert/strict";
import * as SL from "../../web/ads/settings_logic.js";
import { lookLine } from "../../web/ads/prompter_logic.js";

const opus = { name: "Claude Opus 5.5", provider_name: "Claude", price: { in: 4, out: 20 } };
const counted = { style: { tokens_in: 5210, tokens_out: 2000, cost: 0.06084, skill: false }, direct: { tokens_in: 21345, tokens_out: 2000, cost: 0.12538, skill: true } };

test("the price line says what the server counted, the director skill with Direct", () => {
  assert.equal(SL.PASS_TOKENS, undefined);  // the page no longer guesses 3,000 tokens for Direct
  assert.equal(SL.passCost, undefined);
  const line = SL.passLine(opus, counted);
  assert.match(line, /^Writing with Claude Opus 5\.5 \(Claude\), paid from your account, with no limit set on the answer\./);
  assert.match(line, /Refine sends about 5,210 tokens and costs about \$0\.06\./);
  assert.match(line, /Direct sends about 21,345 tokens, your director skill with it, and costs about \$0\.13\./);
  assert.match(line, /One press is one request\.$/);
  assert.doesNotMatch(line, /3,000/);
});

test("before the count comes, or when a pass cannot be counted, the line says so", () => {
  assert.equal(SL.passLine(opus, null), "Writing with Claude Opus 5.5 (Claude), paid from your account. Counting what one press sends. One press is one request.");
  const one = SL.passLine(opus, { style: null, direct: counted.direct, why: { style: "choose a style first" } });
  assert.match(one, /Refine cannot be counted now: choose a style first\./);
  assert.match(SL.passLine({ ...opus, price: null }, counted), /does not know this model's price \(type it in Settings\)\. One press is one request\.$/);
  assert.equal(SL.passLine(null, counted), "");
});

test("one press of Refine these words, as counted", () => {
  assert.equal(SL.priceWords({ tokens_in: 4120, tokens_out: 2000, cost: 0.05648 }), "about $0.06 (about 4,120 tokens in)");
  assert.equal(SL.priceWords({ tokens_in: 4120, tokens_out: 2000, cost: null }), "price not known (about 4,120 tokens in)");
  assert.equal(SL.priceWords(null), "");
});

test("the look an AI pass writes for is named", () => {
  assert.equal(lookLine(null), "");
  assert.equal(lookLine({ name: "Ink wash", words: "Monochrome ink-wash painting." }),
    "The AI writes for the film's look, Ink wash: the look every prompt states (Story, Look and places).");
  const words = "A finished rich digital painting that moves like a living oil painting: simplified solid forms, visible descriptive brushwork and bristle texture.";
  const l = lookLine({ name: "", words });
  assert.match(l, /^The AI writes for the film's look, "A finished rich digital painting that moves like a living oil painting: simplified solid\.\.\.": the look every prompt states \(Story, Look and places\)\.$/);
  assert.equal(lookLine({ name: "", words: "" }), "The film has no look words yet (Story, Look and places), so the AI leaves the look to the app.");
});

test("each press of Direct the words says the price is being counted until the server's count comes", async () => {
  const { passLine } = await import("../../web/ads/editshot_logic.js");
  assert.equal(passLine("style", opus, null), "Refine in the film's look: Claude Opus 5.5 (Claude), paid from your account: counting what one press sends.");
  assert.match(passLine("style", opus, SL.priceWords({ tokens_in: 4120, tokens_out: 2000, cost: 0.05648 })), /paid from your account: about \$0\.06 \(about 4,120 tokens in\) for one press\./);
});

test("the drawer says which pass writes for the film's look", () => {
  assert.equal(lookLine({ name: "Ink wash", words: "Monochrome ink-wash painting." }, "Direct"),
    "Direct writes for the film's look, Ink wash: the look every prompt states (Story, Look and places).");
});

// ---------------------------------------------------------------- the reviews of step 3 (2026-11-26)
test("a paid press waits for its price; a count that failed or is for another AI is said, and the press is open", () => {
  const counted2 = { ...counted, ai: "claude-opus-5-5" };
  const model = { ...opus, model: "claude-opus-5-5" };
  // counting: the paid buttons wait (review, safety I1)
  assert.equal(SL.priceComing(model, null), true);
  assert.equal(SL.priceComing(model, undefined), true);
  assert.equal(SL.priceComing(model, counted2), false);
  assert.equal(SL.priceComing(null, null), false);  // the local AI is free: nothing to wait for
  assert.equal(SL.priceComing({ ...model, price: null }, null), false);  // a price nobody knows is said, not waited for
  // the count failed: said, and the press is open as for an unknown price
  const failed = { failed: "The project could not be read." };
  assert.equal(SL.priceComing(model, failed), false);
  assert.equal(SL.passLine(model, failed), "Writing with Claude Opus 5.5 (Claude), paid from your account. One press cannot be counted now: The project could not be read. One press is one request.");
  // a count for another model is not shown under this one's name (review, N6)
  const other = { ...counted, ai: "claude-sonnet-5-5" };
  assert.equal(SL.priceComing(model, other), false);
  assert.match(SL.passLine(model, other), /One press cannot be counted now: the AI chosen in Settings has changed\. A press sends nothing; it brings the price for the AI chosen now\./);
  assert.doesNotMatch(SL.passLine(model, other), /21,345/);
});

test("each press of Direct the words says why it cannot be counted", async () => {
  const { passLine } = await import("../../web/ads/editshot_logic.js");
  assert.equal(passLine("direct", opus, "", "there are no words in this shot to direct yet: write what happens first"),
    "Direct the shot: Claude Opus 5.5 (Claude), paid from your account: one press cannot be counted now: there are no words in this shot to direct yet: write what happens first.");
});

test("a film with no look words: each pass says what it does with the look", () => {
  assert.equal(lookLine({ name: "", words: "" }), "The film has no look words yet (Story, Look and places), so the AI leaves the look to the app.");
  assert.equal(lookLine({ name: "", words: "" }, "Direct"), "The film has no look words yet (Story, Look and places), so Direct keeps the look the wording already has.");
});

test("the drawer's Refine in the style says when it is not the film's look", async () => {
  const { refineLookLine } = await import("../../web/ads/prompter_logic.js");
  const look = { style: "", name: "", words: "A finished rich digital painting." };
  assert.equal(refineLookLine({ slug: "cozy_realistic", name: "Cozy realistic" }, { key: "fresh_rain", name: "Fresh rain" }, look),
    "Refine in the style writes in Cozy realistic, Fresh rain, not in the film's look.");
  assert.equal(refineLookLine({ slug: "ink_wash", name: "Ink wash" }, null, { ...look, style: "ink_wash", name: "Ink wash" }), "");
  assert.equal(refineLookLine(null, null, look), "");
  assert.equal(refineLookLine({ slug: "ink_wash", name: "Ink wash" }, null, null), "");  // a Library picture: no film look to hold it to
});

test("accepting a directed answer keeps the film's style, not the drawer's", async () => {
  const { acceptStyle } = await import("../../web/ads/prompter_logic.js");
  assert.deepEqual(acceptStyle({ style: "", variant: "" }, "cozy_realistic", "fresh_rain"), { style: "", variant: "" });
  assert.deepEqual(acceptStyle({ style: "ink_wash", variant: "misty" }, "cozy_realistic", "fresh_rain"), { style: "ink_wash", variant: "misty" });
  assert.deepEqual(acceptStyle(null, "cozy_realistic", "fresh_rain"), { style: "cozy_realistic", variant: "fresh_rain" });
});

test("the note about a shot's own style is said once in this browser, and each time where nothing is kept", async () => {
  const store = new Map();
  globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) };
  const { saidOnce, markSaid } = await import("../../web/ads/ui.js");
  assert.equal(saidOnce("own-style|temple|S01"), false);
  markSaid("own-style|temple|S01");
  assert.equal(saidOnce("own-style|temple|S01"), true);
  assert.equal(saidOnce("own-style|temple|S02"), false);
  markSaid("own-style|temple|S01");
  assert.deepEqual(JSON.parse(store.get("ads.said")), ["own-style|temple|S01"]);
  globalThis.localStorage = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
  markSaid("own-style|temple|S03");
  assert.equal(saidOnce("own-style|temple|S03"), false);
  delete globalThis.localStorage;
});

test("the drawer points to Story for the film's look and never sets it itself", async () => {
  const fs = await import("node:fs");
  const src = fs.readFileSync(new URL("../../web/ads/prompter.js", import.meta.url), "utf8");
  const line = src.split("\n").find((l) => l.includes("Set the film's look in Story"));
  assert.ok(line && line.includes("ctx.openLook()") && !line.includes("setStyle"), line);
  assert.doesNotMatch(src, /Make it the film's style/);
  assert.doesNotMatch(src, /choose_for_film|\/story\/look|style\/choose/);
  // the paid buttons wait while the price is counted
  assert.match(src, /const waiting = priceComing\(cloud, st\.passes\)/);
  assert.match(src, /btn\("Direct the shot", \{ disabled: st\.busy \|\| waiting/);
  // Accept sends the style the answer was written for (acceptStyle), not the drawer's
  assert.match(src, /const kept = acceptStyle\(look, inForce\(st\), st\.variant\);\s*const r = await ctx\.post\("\/ads\/api\/prompter\/accept", \{[^}]*style: kept\.style, variant: kept\.variant/);
  const shot = fs.readFileSync(new URL("../../web/ads/shot.js", import.meta.url), "utf8");
  assert.match(shot, /if \(counting\) return;/);
  assert.match(shot, /counting = !!\(wordsCloud && wordsCloud\.price\); hold\(\);/);
});
