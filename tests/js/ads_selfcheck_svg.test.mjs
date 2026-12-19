// The interface check measures text as it is seen. The rain map's labels are an SVG drawn at the take's size and scaled
// to fit, so their style says 25.6 px for a label that is 13 px on screen (Tea Estate Hut, 2026-11-24: 12 of 13 checks).
import { test } from "node:test";
import assert from "node:assert/strict";
import { seenPx } from "../../web/ads/selfcheck.js";
import { onScreen } from "../../web/ads/rain_logic.js";

test("a label scaled down to fit is checked at the size it is seen", () => {
  const k = onScreen(768, 300);  // a 768-wide take shown 300 px wide: the label's style is 13 x 2.56 = 33.3 px
  assert.equal(seenPx(k.font, 300 / 768), 13);
  assert.equal(seenPx(25.6, 1 / 1.97), 13);  // layout rounding: a hair off 13 is 13
});

test("text that is not in a scaled picture is checked as it is", () => {
  assert.equal(seenPx(25.6, 1), 25.6);
  assert.equal(seenPx(14, 1), 14);
  assert.equal(seenPx(30, 0.5), 15);  // scaled, and not near a size of the ramp: still a fail, as it should be
});
