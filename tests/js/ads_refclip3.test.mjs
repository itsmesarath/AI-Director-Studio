// References, opening on the still (MiniMax H3's multi-frame reference template): the shot page's words for the third choice.
import { test } from "node:test";
import assert from "node:assert/strict";
import { CLIP_FROM, CLIP_FROM_HELP, startsFrom, engineWord, refRows, canClip, showsRefForm, OPENING_FORM_NOTE } from "../../web/ads/refclip_logic.js";

test("refclip3: a third choice, after the two that were there", () => {
  assert.deepEqual(CLIP_FROM, [["still", "From the still"], ["references", "From references"], ["still_refs", "From references, opening on the still"]]);
  assert.equal(startsFrom({ clip_from: "still_refs" }), "still_refs");
  assert.equal(startsFrom({ clip_from: "something else" }), "still");
  assert.match(CLIP_FROM_HELP, /Opening on the still: the approved still is the first frame/);
  assert.ok(!/\b(unlock|cinematic|epic)\b/i.test(CLIP_FROM_HELP));
});

test("refclip3: the card names the engine and the still as Picture 1", () => {
  assert.equal(engineWord({ clip_from: "still_refs" }), "MiniMax H3, from reference pictures, opening on the still");
  assert.equal(engineWord({ clip_from: "still_refs", carry: { from: "S03" } }), "MiniMax H3, carried on");
  const rows = refRows({ refs: [
    { k: 1, role: "still", name: "S04's still", n: 4, file: "media/stills/S04/S04_still004.png" },
    { k: 2, item: "PL", role: "place", name: "Flat Rooftop, dusk", n: 1, file: "media/pl.png" },
    { k: 5, item: "OB_RED_PAPER_KITE_MENDED", role: "object", name: "Red paper kite", n: 1, file: "media/kite.png" },
  ] });
  assert.deepEqual(rows.map((r) => r.label), ["Picture 1: S04's still v4", "Picture 2: Flat Rooftop, dusk v1", "Picture 5: Red paper kite v1"]);
  assert.equal(rows[0].meta, "The first frame: the clip opens exactly on it");
});

test("refclip3: the clip card needs the still, as a clip from the still does", () => {
  assert.equal(canClip({ state: "missing" }, { clip_from: "still_refs" }, 0), false);
  assert.equal(canClip({ state: "approved" }, { clip_from: "still_refs" }, 0), true);
  assert.equal(canClip({ state: "needs_redoing" }, { clip_from: "still_refs" }, 0), true);
});

test("a clip that opens on its still shows no prompt-form choice, and the help does not promise the new look in the first frame", () => {
  assert.equal(showsRefForm({ clip_from: "references" }), true);
  assert.equal(showsRefForm({ clip_from: "still_refs" }), false);
  assert.equal(showsRefForm(null), false);
  assert.match(OPENING_FORM_NOTE, /always written as plain paragraphs/);
  assert.ok(!/can be shown as it is now/.test(CLIP_FROM_HELP) && /make the still again/.test(CLIP_FROM_HELP));
});
