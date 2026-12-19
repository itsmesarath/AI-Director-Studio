// Open on the last frame of the shot before: the shot page's words (web/ads/refclip_logic.js). Pure, no DOM.
import test from "node:test";
import assert from "node:assert/strict";
import { CLIP_FROM, clipFromChoices, PREV_HELP, OPEN_PREV_LABEL, OPEN_PREV_HELP, PREV_TOAST, startsFrom, engineWord, refRows, canClip, noStillWord } from "../../web/ads/refclip_logic.js";

test("the fourth choice is offered from the second shot on, and names the shot before", () => {
  assert.deepEqual(clipFromChoices(undefined), CLIP_FROM);
  assert.equal(CLIP_FROM.length, 3);
  const c = clipFromChoices("S03");
  assert.deepEqual(c.slice(0, 3), CLIP_FROM);
  assert.deepEqual(c[3], ["prev_refs", "From references, opening on the last frame of S03"]);
  assert.equal(OPEN_PREV_LABEL, "Every shot opens on the last frame of the one before");
  assert.equal(PREV_TOAST("S04", "S03"), "S04: the clip opens on the last frame of S03, with reference pictures");
  for (const w of [PREV_HELP, OPEN_PREV_HELP, OPEN_PREV_LABEL, c[3][1]]) assert.ok(!/\b(unlock|cinematic|epic)\b/i.test(w));
});

test("what the shot starts from is the server's word, the film's setting counted", () => {
  assert.equal(startsFrom({}, "prev_refs"), "prev_refs");
  assert.equal(startsFrom({ clip_from: "prev_refs" }, "still"), "still");  // the first shot, moved there: the server says still
  assert.equal(startsFrom({ clip_from: "references" }), "references");  // no word from the server: the shot's own, as before
  assert.equal(startsFrom({}), "still");
  assert.equal(canClip({ state: "approved", not_needed: true, prev: "S03" }, {}, 0, "prev_refs"), true);
  assert.equal(canClip({ state: "missing" }, {}, 0, "prev_refs"), true);
});

test("the card says which take and frame it opens on", () => {
  const card = { clip_from: "prev_refs", open_prev: { shot: "S03", take: 2, frame: 203 },
    refs: [{ k: 1, role: "still", name: "S03's last frame", file: "media/frames/S04_from_S03_t002_f203_abcd1234.png", from_prev: { shot: "S03", take: 2, frame: 203 } },
      { k: 2, role: "place", item: "PL", name: "Flat Rooftop, dusk", n: 1, file: "media/p.png" }] };
  assert.equal(engineWord(card), "MiniMax H3, from reference pictures, opening on the last frame of S03");
  const rows = refRows(card);
  assert.equal(rows[0].label, "Picture 1: S03's last frame");
  assert.equal(rows[0].meta, "The first frame: take 2's frame 203, where the Cut ends S03. The clip opens exactly on it");
  assert.equal(rows[1].meta, "The place: the background");
  assert.equal(noStillWord({ prev: "S03", not_needed: true }, "S03"),
    "This shot's clip opens on the last frame of S03's kept take, so it needs no still of its own. To make it from a still, choose From the still under Clip.");
});

test("a frame not cut out yet shows no picture on the card and says it is cut out at the press (review, 2026-11-20)", () => {
  const fp = { shot: "S03", take: 2, frame: 203 };
  const [pending] = refRows({ refs: [{ k: 1, role: "still", name: "S03's last frame", file: "media/frames/x.png", pending: true, from_prev: fp }] });
  assert.equal(pending.file, null);
  assert.equal(pending.meta, "The first frame: take 2's frame 203, where the Cut ends S03. The clip opens exactly on it. It is cut out of the take when you press Make the clip");
  const [made] = refRows({ refs: [{ k: 1, role: "still", name: "S03's last frame", file: "media/frames/x.png", from_prev: fp }] });
  assert.equal(made.file, "media/frames/x.png");
  assert.equal(made.meta, "The first frame: take 2's frame 203, where the Cut ends S03. The clip opens exactly on it");
});
