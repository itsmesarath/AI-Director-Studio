// AI Director Studio: the Prompter's pure helpers (the side-by-side comparison, the style in force, where a prompt came from).
import test from "node:test";
import assert from "node:assert/strict";
import { words, wordDiff, styleInForce, sourceWord } from "../../web/ads/prompter_logic.js";

test("a prompt is split into words, with line breaks kept as their own tokens", () => {
  assert.deepEqual(words("a  wide shot.\n\noverall_soundscape: Rain."), ["a", "wide", "shot.", "\n\n", "overall_soundscape:", "Rain."]);
  assert.deepEqual(words(""), []);
});

test("the comparison marks what is gone on the left and what is new on the right", () => {
  const before = "[Shot 1] A wide shot of the lane. [Shot 2] At 00:04.000, the camera cuts to a close-up of Mira.";
  const after = "[Shot 1] Graphite on paper. A wide shot of the lane. [Shot 2] At 00:04.000, the camera cuts to a close-up of Mira.";
  const d = wordDiff(before, after);
  assert.equal(d.left.every((x) => x.same), true);                       // nothing was taken away
  assert.deepEqual(d.right.filter((x) => !x.same).map((x) => x.t), ["Graphite", "on", "paper."]);
  assert.equal(d.added, 3);
  assert.equal(d.removed, 0);
  assert.equal(d.right.map((x) => x.t).join(" "), after);               // the right side is the refined prompt, word for word
  assert.equal(d.left.map((x) => x.t).join(" "), before);
  const swap = wordDiff("a red dress", "a blue dress");
  assert.deepEqual([swap.left.filter((x) => !x.same).map((x) => x.t), swap.right.filter((x) => !x.same).map((x) => x.t)], [["red"], ["blue"]]);
  assert.equal(wordDiff("same words here", "same words here").added, 0);
});

test("two very long prompts are shown plainly instead of compared", () => {
  const long = Array.from({ length: 30 }, (_, i) => "w" + i).join(" ");
  const d = wordDiff(long, long + " more", 20);
  assert.equal(d.tooLong, true);
  assert.equal(d.right.length, 31);
  assert.equal(d.right.every((x) => x.same), true);
});

test("a shot's own style wins over the film's", () => {
  assert.deepEqual(styleInForce({ slug: "painting", variant: "" }, { slug: "realistic" }), { slug: "painting", variant: "", from: "own" });
  assert.deepEqual(styleInForce(null, { slug: "anime_realistic", variant: "stormy_night" }), { slug: "anime_realistic", variant: "stormy_night", from: "film" });
  assert.deepEqual(styleInForce({ slug: "" }, null), { slug: "", variant: "", from: "" });
});

test("the line under a prompt says where it came from", () => {
  const acc = { text: "refined words", stale: false };
  assert.match(sourceWord(acc, "refined words ", "built words"), /^Accepted in the Prompter/);
  assert.match(sourceWord(acc, "built words", "built words"), /^Built by the app/);
  assert.match(sourceWord(acc, "my own words", "built words"), /^Edited by you/);
  assert.match(sourceWord({ text: "refined words", stale: true }, "refined words", "built words"), /^Edited by you/);  // out of date: no longer the accepted one
  assert.match(sourceWord(null, "built words", "built words"), /^Built by the app/);
});
