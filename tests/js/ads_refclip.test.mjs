// A clip from reference pictures (MiniMax H3 Ref2VA): the shot page's words for the choice and the run card.
import { test } from "node:test";
import assert from "node:assert/strict";
import { CLIP_FROM, CLIP_FROM_HELP, RATE_EXAMPLE, startsFrom, engineWord, refRows, canClip, noStillWord } from "../../web/ads/refclip_logic.js";

test("refclip: the still stays the default, and the choice is plain options", () => {
  assert.deepEqual(CLIP_FROM.slice(0, 2), [["still", "From the still"], ["references", "From references"]]);  // the third: tests/js/ads_refclip3.test.mjs
  assert.equal(startsFrom({}), "still");
  assert.equal(startsFrom({ clip_from: "still" }), "still");
  assert.equal(startsFrom({ clip_from: "references" }), "references");
  assert.equal(startsFrom(null), "still");
  for (const w of [CLIP_FROM_HELP, RATE_EXAMPLE]) assert.ok(!/\b(unlock|cinematic|epic)\b/i.test(w));
});

test("refclip: the run card names the engine and each picture in the order the engine is given them", () => {
  assert.equal(engineWord({ clip_from: "still" }), "MiniMax H3, first frame");
  assert.equal(engineWord({ clip_from: "references" }), "MiniMax H3, from reference pictures");
  assert.equal(engineWord({ clip_from: "references", carry: { from: "S01" } }), "MiniMax H3, carried on");
  const rows = refRows({ refs: [
    { k: 1, item: "PL", role: "place", name: "Flat Rooftop, dusk", n: 2, file: "media/pl.png", crop: [0, 0, 0.5, 0.6] },
    { k: 2, item: "CH", role: "person", name: "Dadu", n: 1, file: "media/dadu.png" },
    { k: 3, item: "OB", role: "object", name: "Red paper kite", n: null, file: null },
  ] });
  assert.deepEqual(rows.map((r) => r.label), ["Picture 1: Flat Rooftop, dusk v2", "Picture 2: Dadu v1", "Picture 3: Red paper kite"]);
  assert.deepEqual(rows.map((r) => r.meta), ["The place, cut to this shot's frame: the background", "Kept exactly: the face, proportions and costume", "Not approved yet"]);
  assert.equal(rows[2].file, null);
  assert.deepEqual(refRows({ refs: null }), []);
  assert.deepEqual(refRows(null), []);
});

test("refclip: the clip card opens for a shot made from references, with no still", () => {
  assert.equal(canClip({ state: "missing" }, {}, 0), false);
  assert.equal(canClip({ state: "missing" }, { clip_from: "references" }, 0), true);
  assert.equal(canClip({ state: "approved" }, {}, 0), true);
  assert.equal(canClip({ state: "draft" }, {}, 2), true);
  assert.match(noStillWord({ not_needed: true, refs: true }, "S01", ""), /made from reference pictures/);
  assert.equal(noStillWord({ not_needed: true }, "S01", "its motion"), "This shot carries on from S01's clip (its motion). It starts on that clip's last frames, so it has no still of its own.");
});
