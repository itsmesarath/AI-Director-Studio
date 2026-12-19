// Phase 2, step 2: ask before any change drops the words in force. The band's words, which refusals the page asks about,
// Save the shot's band naming the shot, and the Prompter's earlier prompts with Show older.
import { test } from "node:test";
import assert from "node:assert/strict";
import { dropLine, changeBand, dropsToAsk, CHANGE_IT, LEAVE_IT, NOT_CHANGED } from "../../web/ads/guard_logic.js";
import { saveBand } from "../../web/ads/editshot_logic.js";
import { historyShown, HISTORY_SHOWN } from "../../web/ads/prompter_logic.js";

const ACC = { shot: "S02", kind: "clip", from: "prompter", label: "Directed on 23 Nov" };
const TYPED = { shot: "S03", kind: "still", from: "typed", label: "Your wording from version 2" };
const GONE = { shot: "S04", kind: "clip", from: "prompter", label: "Refined in Ink wash on 15 Nov", removed: true };

test("each line names its shot, the clip or the still, and where the words came from", () => {
  assert.equal(dropLine(ACC), "S02's clip: the prompt accepted in the Prompter (Directed on 23 Nov).");
  assert.equal(dropLine(TYPED), "S03's still: your wording from version 2.");
  assert.equal(dropLine(GONE), "S04's clip: the prompt accepted in the Prompter (Refined in Ink wash on 15 Nov), which goes with the shot.");
  // a drop from an older server, with no shot, reads as Phase 1 wrote it
  assert.equal(dropLine({ kind: "still", from: "typed", label: "Your wording from version 2" }), "The still: Your wording from version 2.");
});

test("the band every guarded change shows: two presses, and never a keep-my-prompt", () => {
  const b = changeBand([ACC, TYPED, GONE]);
  assert.equal(b.lead, "This change means these words would stop being used:");
  assert.deepEqual(b.lines, [dropLine(ACC), dropLine(TYPED), dropLine(GONE)]);
  assert.match(b.after, /An accepted prompt is kept, not deleted: it stays with the shot, marked out of date/);
  assert.match(b.after, /Typed wording stays with its run/);
  assert.match(b.after, /A shot that is taken out or planned again takes its words with it\./);
  assert.deepEqual(b.buttons, [CHANGE_IT, LEAVE_IT]);
  assert.deepEqual(b.buttons, ["Change it, and use the words from the fields", "Don't change it"]);
  assert.ok(b.buttons.every((x) => !/keep/i.test(x)));
  // only a shot taken out: nothing is said about the Prompter, Undo or what H3 would read
  const g = changeBand([GONE]);
  assert.doesNotMatch(g.after, /Prompter|Undo|H3 would read/);
  assert.equal(changeBand([]), null);
  assert.equal(changeBand(undefined), null);
  assert.match(NOT_CHANGED, /Nothing was changed/);
});

test("the page asks about a 409 with drops, except Save the shot's own and a request already sent with use", () => {
  const err = { status: 409, more: { drops: [ACC] } };
  assert.deepEqual(dropsToAsk("/ads/api/shot/join", err, { name: "x" }), [ACC]);
  assert.deepEqual(dropsToAsk("/ads/api/bin/item", err, { name: "x", confirm: "BIN" }), [ACC]);
  assert.equal(dropsToAsk("/ads/api/shot/edit", err, { name: "x" }), null);  // its band is inside its dialog
  assert.equal(dropsToAsk("/ads/api/shot/join", err, { name: "x", use: "fields" }), null);
  assert.equal(dropsToAsk("/ads/api/shot/join", { status: 409, more: { error: "x" } }, {}), null);
  assert.equal(dropsToAsk("/ads/api/shot/join", { status: 400, more: { drops: [ACC] } }, {}), null);
  assert.equal(dropsToAsk("/ads/api/shot/join", { status: 409, more: { drops: [] } }, {}), null);
});

test("Save the shot's band names the shot, a later one included", () => {
  const b = saveBand([{ shot: "S01", kind: "clip", from: "prompter", label: "Directed on 23 Nov" }, { shot: "S04", kind: "clip", from: "typed", label: "Your wording from take 2" }]);
  assert.deepEqual(b.lines, ["S01's clip: the prompt accepted in the Prompter (Directed on 23 Nov).", "S04's clip: your wording from take 2."]);
  assert.deepEqual(b.buttons, ["Save, and use the words from the fields", "Don't save"]);
});

test("the Prompter lists the newest 20 earlier prompts, and Show older the rest", () => {
  const hist = Array.from({ length: 25 }, (_, i) => ({ at: `2026-11-${String(26 - (i % 20)).padStart(2, "0")}`, n: i }));
  assert.equal(HISTORY_SHOWN, 20);
  const a = historyShown(hist, false);
  assert.equal(a.shown.length, 20);
  assert.equal(a.older, 5);
  assert.equal(a.shown[0].n, 0);  // newest first, as the server sends them
  const b = historyShown(hist, true);
  assert.equal(b.shown.length, 25);
  assert.equal(b.older, 0);
  assert.deepEqual(historyShown(undefined, false), { shown: [], older: 0, back: false });
});

// ---- after the reviews (2026-11-26)
import { noteKind, afterLine } from "../../web/ads/guard_logic.js";
import { keyAction } from "../../web/ads/keys_logic.js";

test("Change it sends back the drops it showed, and a band that grew in between is asked about again", () => {
  const more = { shot: "S03", kind: "clip", from: "prompter", label: "Directed on 26 Nov" };
  assert.deepEqual(dropsToAsk("/ads/api/project/words", { status: 409, more: { drops: [ACC, more] } }, { name: "x", use: "fields", seen: [ACC] }), [ACC, more]);
  // sent with use and nothing seen (Save the shot of an older page): never asked about again here
  assert.equal(dropsToAsk("/ads/api/project/words", { status: 409, more: { drops: [ACC] } }, { name: "x", use: "fields" }), null);
});

test("a new plan's lost prompts are said to go with the shot, not to stay in the Prompter", () => {
  const replanned = { ...ACC, removed: true };
  assert.equal(afterLine([replanned]), "A shot that is taken out or planned again takes its words with it.");
});

test("Don't change it is the owner's choice, not a fault: its note is not shown as one", () => {
  assert.equal(noteKind(NOT_CHANGED, "bad"), "info");
  assert.equal(noteKind("The film could not be read", "bad"), "bad");
  assert.equal(noteKind("Saved", undefined), undefined);
});

test("Escape on a band over a dialog closes the band only, so the dialog under it keeps what was typed", () => {
  const app = { view: "app", tab: "board" };
  assert.deepEqual(keyAction({ key: "Escape" }, { ...app, dialog: true, dialogs: 2 }), { do: "closeTop" });
  assert.deepEqual(keyAction({ key: "Escape" }, { ...app, dialog: true, dialogs: 1 }), { do: "closeLayers" });
  assert.deepEqual(keyAction({ key: "Escape" }, { ...app, dialog: true }), { do: "closeLayers" });
});

test("Show older can be taken back to the newest 20", () => {
  const hist = Array.from({ length: 25 }, (_, i) => ({ n: i }));
  assert.equal(historyShown(hist, true).back, true);
  assert.equal(historyShown(hist, false).back, false);
  assert.equal(historyShown(hist.slice(0, 5), true).back, false);
});
