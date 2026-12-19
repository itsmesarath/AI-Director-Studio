// Edit the shot, Phase A (2026-11-24): one take, moments, the prompt split at camera cuts, H3 labels taken out.
import { test } from "node:test";
import assert from "node:assert/strict";
import { oneTake, nextMomentAt, shotFields, promptParts, cutWord, tidy, hasLabel, sourceLine, withWords, passLine, WORDS_GO } from "../../web/ads/editshot_logic.js";

test("make it one take keeps the first cut and turns each later cut's words into a moment at its time", () => {
  const cuts = [{ start: 0, size: "MWS", camera: "static", action: "Latha leans back", moments: [] },
    { start: 3, size: "CU", camera: "slow push", action: "Latha rests, eyes closed", moments: [{ at: 5, action: "the flame flickers" }] }];
  const one = oneTake(cuts);
  assert.equal(one.length, 1);
  assert.equal(one[0].size, "MWS");
  assert.deepEqual(one[0].moments, [{ at: 3, action: "Latha rests, eyes closed" }, { at: 5, action: "the flame flickers" }]);
  assert.deepEqual(oneTake([cuts[0]]).length, 1);
});

test("a new moment goes halfway through the time left in its cut, on a half second", () => {
  assert.equal(nextMomentAt({ start: 0, moments: [] }, 7), 3.5);
  assert.equal(nextMomentAt({ start: 0, moments: [{ at: 6 }] }, 7), 6.5);
  assert.equal(nextMomentAt({ start: 0, moments: [{ at: 6.5 }] }, 7), null);
});

test("the dialog sends its cuts with their moments, leaving out empty moments", () => {
  const f = shotFields({ length: "7", opens: "", sound: "rain", music: "", lines: [], narration: [], continuity: { sides: {} },
    cuts: [{ start: 0, size: "WS", angle: "", camera: "static", subject: "", action: "x", moments: [{ at: 3, action: "y" }, { at: 4, action: " " }] }] });
  assert.equal(f.length_s, 7);
  assert.deepEqual(f.cuts[0].moments, [{ at: 3, action: "y" }]);
  assert.deepEqual(f.sides, {});
});

test("the prompt is split where H3 is told to cut the camera, and the alignment line is not a cut", () => {
  const text = "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n" +
    "integrated_multimodal_description: [Shot 1] A wide shot. [Shot 2] At 00:03.000, the camera cuts to a close-up of Latha: she rests.";
  const parts = promptParts(text);
  assert.deepEqual(parts.filter((x) => x.cut).map((x) => x.at), [3]);
  assert.ok(parts[parts.length - 1].text.startsWith("At 00:03.000, the camera cuts to"));
  assert.equal(cutWord(3), "H3 will cut the camera here, at 3 s");
  const plain = promptParts("She sits. Then, about 6 seconds in, the picture cuts to a close-up of Amma.");
  assert.deepEqual(plain.filter((x) => x.cut).map((x) => x.at), [6]);
  assert.equal(promptParts("[Shot 1] one take").filter((x) => x.cut).length, 0);
});

test("tidy takes H3's labels out of a pasted sound field and gives its music to the music field", () => {
  const t = tidy("overall_soundscape: Gentle rain on a roof. non_diegetic_music: A solo bamboo flute.", "");
  assert.deepEqual(t, { sound: "Gentle rain on a roof.", music: "A solo bamboo flute." });
  assert.deepEqual(tidy("Overall_soundscape: rain", "a flute"), { sound: "rain.", music: "a flute." });
  assert.ok(hasLabel("x [Shot 2] y") && !hasLabel("rain on the roof"));
});

test("the source line says when an accepted or typed prompt is out of date", () => {
  // Phase 1 (2026-11-26): the line is made from the server's in_force answer (its source, its label, its reason)
  assert.match(sourceLine({ source: "prompter", accepted: { label: "Refined in Ink wash on 15 Nov" } }), /accepted in the Prompter/);
  assert.match(sourceLine({ source: "built", why: "The prompt accepted in the Prompter was written for an earlier version of this shot, so it is not used." }), /earlier version/);
  assert.match(sourceLine({ source: "built", why: "Your wording from the last run was written for an earlier version of this shot, so it is not used." }), /Your wording from the last run/);
  assert.equal(sourceLine({ source: "built" }), "Built by the app from this shot's fields.");
});

test("refined words go into the cuts' words only; framing, camera, start and moments stay", () => {
  const cuts = [{ start: 0, size: "MWS", camera: "static", angle: "", action: "Latha leans back", moments: [{ at: 3, action: "the flame flickers" }] }];
  const out = withWords(cuts, { cuts: ["Latha leans back against the warm wall"] });
  assert.equal(out[0].action, "Latha leans back against the warm wall");
  assert.equal(out[0].size, "MWS");
  assert.deepEqual(out[0].moments, [{ at: 3, action: "the flame flickers" }]);
  assert.notEqual(out[0].moments, cuts[0].moments);  // a copy: Put the earlier words back keeps the old ones
  assert.equal(withWords(cuts, { cuts: ["a", "b"] }), cuts);  // the wrong number of cuts changes nothing
});

test("the line under each press of Direct the words says it is free, or what a paid model costs", () => {
  assert.match(passLine("style", null), /free/);
  assert.match(passLine("style", { name: "Claude", provider_name: "Anthropic" }, "about $0.02"), /paid from your account: about \$0\.02/);
  assert.match(WORDS_GO, /nothing is saved until you press Save the shot/);
});
