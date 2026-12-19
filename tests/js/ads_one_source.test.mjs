// One answer to "which words will H3 read" (Phase 1, 2026-11-26): the server's in_force answer turned into one line, the
// same on the run card, in Edit the shot and in the Prompter; Save the shot's band; the opening of a first-frame clip;
// the Prompter's note when the style chosen now is not the one the accepted prompt was written in.
import { test } from "node:test";
import assert from "node:assert/strict";
import { sourceLine, leadLine, boxLine, boxOf, reopenBox, SAVED_NOTE, CHANGED_NOTE, saveBand, opensNote, opensOnStill, refineLine } from "../../web/ads/editshot_logic.js";
import { styleNote, drawerLine, keepOffered, boxUntouched } from "../../web/ads/prompter_logic.js";

const BUILT = "integrated_multimodal_description: built words";
const ACC = { text: "integrated_multimodal_description: refined words", stale: false, label: "Refined in Ink wash on 15 Nov", style: "ink_wash" };
const TYPED = { text: "my own words", current: true, label: "take 3" };
// the five states the server can be in for one shot's clip, as shotruns.in_force answers them
const STATES = {
  built: { source: "built", text: BUILT, built: BUILT, why: "", accepted: null, typed: null, base: { source: "built", text: BUILT } },
  prompter: { source: "prompter", text: ACC.text, built: BUILT, why: "", accepted: ACC, typed: null, base: { source: "prompter", text: ACC.text } },
  acceptedStale: { source: "built", text: BUILT, built: BUILT, accepted: { ...ACC, stale: true }, typed: null, base: { source: "built", text: BUILT },
    why: "The prompt accepted in the Prompter (Refined in Ink wash on 15 Nov) was written for an earlier version of this shot, so it is not used." },
  typed: { source: "typed", text: TYPED.text, built: BUILT, accepted: ACC, typed: TYPED, base: { source: "prompter", text: ACC.text },
    why: "The prompt accepted in the Prompter (Refined in Ink wash on 15 Nov) came before your wording, so it is not used." },
  typedOld: { source: "built", text: BUILT, built: BUILT, accepted: null, typed: { ...TYPED, current: false }, base: { source: "built", text: BUILT },
    why: "Your wording from take 3 was written for an earlier version of this shot, so it is not used." },
};

test("one line says where the words in force come from, with the server's reason", () => {
  assert.equal(sourceLine(STATES.built), "Built by the app from this shot's fields.");
  assert.equal(sourceLine(STATES.prompter), "Uses the prompt accepted in the Prompter (Refined in Ink wash on 15 Nov). The engine gets this wording.");
  assert.match(sourceLine(STATES.acceptedStale), /^Built by the app from this shot's fields\. The prompt accepted in the Prompter \(Refined in Ink wash on 15 Nov\) was written for an earlier version/);
  assert.match(sourceLine(STATES.typed), /^Your wording from take 3\. The engine gets this wording\. The prompt accepted in the Prompter .* came before your wording/);
  assert.match(sourceLine(STATES.typedOld), /^Built by the app .* Your wording from take 3 was written for an earlier version/);
  assert.equal(sourceLine(null), "");
});

test("the run card, Edit the shot and the Prompter say the same line for the words in force, in all five states", () => {
  for (const [name, f] of Object.entries(STATES)) {
    const line = sourceLine(f);
    assert.equal(boxLine(f, f.text), line, name + ": the run card");
    assert.equal(drawerLine(f, f.text, f.accepted, f.built), line, name + ": the Prompter");
  }
});

test("a box moved off the words in force says what it holds now", () => {
  const f = STATES.typed;
  assert.equal(boxLine(f, ACC.text), "Uses the prompt accepted in the Prompter (Refined in Ink wash on 15 Nov). The engine gets this wording.");
  assert.equal(boxLine(STATES.prompter, "something else"), "Edited by you. The engine gets this wording.");
  assert.equal(boxLine(STATES.built, "  " + BUILT + " "), sourceLine(STATES.built));
  assert.equal(boxLine(STATES.typedOld, TYPED.text), "Your wording from take 3. It was written for an earlier version of this shot. The engine gets this wording if you make it now.");
  assert.equal(drawerLine(STATES.typed, ACC.text, ACC, BUILT), "Accepted here (Refined in Ink wash on 15 Nov). Not in use now: " + sourceLine(STATES.typed));
  assert.equal(drawerLine(STATES.prompter, "changed", ACC, BUILT), "Changed by you, not kept yet.");
});

test("Save the shot's band names what would stop being used, where it came from, and what happens to each kind", () => {
  const b = saveBand([{ kind: "clip", from: "prompter", label: "Directed by Claude Sonnet on 15 Nov" }, { kind: "still", from: "typed", label: "Your wording from version 2" }]);
  assert.match(b.lead, /stop being used/);
  assert.deepEqual(b.lines, ["The clip: the prompt accepted in the Prompter (Directed by Claude Sonnet on 15 Nov).", "The still: Your wording from version 2."]);
  assert.match(b.after, /An accepted prompt is kept, not deleted: it stays with the shot, marked out of date/);
  assert.match(b.after, /Typed wording stays with its run, in the run log\. The run card only shows the words now\./);  // step 5b: the card is read only
  assert.deepEqual(b.buttons, ["Save, and use the words from the fields", "Don't save"]);
  // typed wording alone: nothing is said about the Prompter or Undo, which never held it (review of Phase 1)
  const t = saveBand([{ kind: "clip", from: "typed", label: "Your wording from take 7" }]);
  assert.doesNotMatch(t.after, /Prompter|Undo/);
  assert.equal(saveBand([]), null);
  assert.equal(saveBand(undefined), null);
});

test("the help under As the shot opens follows how the clip is made: first frame, reference, carried", () => {
  const first = { mode: "first_frame", reads_opening: false, still_needed: true };
  const ref = { mode: "reference", reads_opening: true, still_needed: false };
  assert.match(opensNote(first), /starts on the still, so the clip does not read it: the still is made from it/);
  assert.ok(opensOnStill(first) && !opensOnStill(ref) && !opensOnStill(null));
  assert.match(refineLine(first), /The still tab/);
  assert.ok(refineLine(first).split(/\s+/).length <= 40, "the line after Refine these words stays short");
  // a reference clip has no still and reads the sentence itself (review of Phase 1: it said "The still is made from it")
  assert.match(opensNote(ref), /no still of its own: the clip reads this sentence itself/);
  assert.doesNotMatch(opensNote(ref), /still is made from it/);
  assert.doesNotMatch(refineLine(ref), /still tab/i);
  assert.match(opensNote({ mode: "reference_opening", reads_opening: true, still_needed: true }), /The clip reads it, and the still is made from it/);
  assert.match(opensNote({ mode: "reference_opening", reads_opening: false, still_needed: false }), /not used for this shot/);
  assert.match(opensNote({ mode: "carry" }), /not read/);
  assert.equal(opensNote(null), opensNote({}));
});

test("the Prompter says when the style chosen now is not the one the accepted prompt was written in", () => {
  const name = (slug) => ({ ink_wash: "Ink wash", clay_stop_motion: "Clay stop-motion" })[slug] || "";
  assert.match(styleNote(ACC, "clay_stop_motion", name), /written in Ink wash.*Clay stop-motion is chosen now.*does not rewrite the accepted prompt/);
  assert.doesNotMatch(styleNote(ACC, "clay_stop_motion", name), /Make uses/);  // untrue when typed wording is in force
  assert.equal(styleNote(ACC, "ink_wash", name), "");
  assert.equal(styleNote({ ...ACC, stale: true }, "clay_stop_motion", name), "");
  assert.equal(styleNote(null, "clay_stop_motion", name), "");
  assert.equal(styleNote({ ...ACC, style: "" }, "clay_stop_motion", name), "");
});

test("the drawer's line for the built prompt not in use, and for an accepted prompt that is out of date", () => {
  // the built prompt in the box while the accepted prompt is in force
  assert.equal(drawerLine(STATES.prompter, BUILT, ACC, BUILT), "Built by the app. Not in use now: " + sourceLine(STATES.prompter));
  // an out-of-date accepted prompt in the box is never said "Accepted here" (review of Phase 1, J10)
  const stale = STATES.acceptedStale;
  const line = drawerLine(stale, ACC.text, stale.accepted, BUILT);
  assert.doesNotMatch(line, /^Accepted here/);
  assert.equal(line, "The prompt accepted here (Refined in Ink wash on 15 Nov), written for an earlier version of this shot: it is not used. In use now: " + leadLine(stale));
  assert.equal(drawerLine(null, ACC.text, ACC, BUILT), "Accepted here (Refined in Ink wash on 15 Nov). The Make button uses it.");
});

test("Keep this wording is not offered for an accepted prompt that is out of date, nor for words already kept", () => {
  const stale = STATES.acceptedStale;
  assert.equal(keepOffered(stale, ACC.text, stale.accepted, BUILT), false);  // re-keeping it would carry old words into the shot
  assert.equal(keepOffered(stale, BUILT, stale.accepted, BUILT), false);
  assert.equal(keepOffered(STATES.typed, TYPED.text, ACC, BUILT), false);
  assert.equal(keepOffered(STATES.prompter, "my new words", ACC, BUILT), true);
  assert.equal(keepOffered(STATES.built, "my new words", null, BUILT), true);
});

test("after Save the shot the drawer's box shows the words in force when it held words the drawer had put there", () => {
  assert.ok(boxUntouched(BUILT, BUILT, STATES.built, null));
  assert.ok(boxUntouched(ACC.text, BUILT, STATES.prompter, ACC));
  assert.ok(boxUntouched(" " + TYPED.text, BUILT, STATES.typed, ACC));
  assert.ok(boxUntouched(ACC.text, BUILT, STATES.acceptedStale, STATES.acceptedStale.accepted));
  assert.ok(!boxUntouched("words I am still writing", BUILT, STATES.prompter, ACC));
});

test("a run card's box starts from the server's answer", () => {
  assert.deepEqual(boxOf(STATES.built), { base: BUILT, last: null, prefill: false, accepted: false });
  assert.deepEqual(boxOf(STATES.prompter), { base: ACC.text, last: null, prefill: false, accepted: true });
  assert.deepEqual(boxOf(STATES.typed), { base: ACC.text, last: TYPED.text, prefill: true, accepted: true });
  assert.deepEqual(boxOf(STATES.typedOld), { base: BUILT, last: TYPED.text, prefill: false, accepted: false });
  assert.equal(boxOf(null), null);
});

test("a card read again never carries wording typed for another build into it (F12; review of Phase 1)", () => {
  const was = { ...STATES.built, sha: "aaa" }, now = { ...STATES.built, sha: "bbb", text: "new built", base: { source: "built", text: "new built" } };
  // typed on the card for the build before: set aside, said, and offered back by a button
  assert.deepEqual(reopenBox(was, now, "typed for the old build", "ticks"), { prompt: null, held: "typed for the old build", note: CHANGED_NOTE });
  assert.deepEqual(reopenBox(was, now, "typed for the old build", "saved"), { prompt: null, held: "typed for the old build", note: SAVED_NOTE });
  assert.match(reopenBox(was, now, "x", "shot").note, /set aside/);
  // words the card had put there itself (the build, the last run's wording) go quietly: the new card fills its own
  assert.deepEqual(reopenBox(was, now, BUILT, "saved"), { prompt: null, held: null, note: "" });
  const wasTyped = { ...STATES.typed, sha: "aaa" };
  assert.deepEqual(reopenBox(wasTyped, now, TYPED.text, "saved"), { prompt: null, held: null, note: "" });
  // the same build (a quality change, an Accept): what was typed stays
  assert.deepEqual(reopenBox(was, { ...was }, "typed here", "shot"), { prompt: "typed here", held: null, note: "" });
  // nothing typed, or the first open
  assert.deepEqual(reopenBox(was, now, null, "saved"), { prompt: null, held: null, note: "" });
  assert.deepEqual(reopenBox(null, now, "typed", "shot"), { prompt: "typed", held: null, note: "" });
  // the last run's wording put back for fields that changed since: back to the words in force
  assert.deepEqual(reopenBox(null, STATES.typedOld, TYPED.text, "shot"), { prompt: null, held: null, note: "" });
});
