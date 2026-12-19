// AI Director Studio: Sizes. The sums for the line-up.
import test from "node:test";
import assert from "node:assert/strict";
import { bars, cmWord, sizesLabel } from "../../web/ads/sizes_logic.js";

test("a size is said in the unit that fits it", () => {
  assert.deepEqual([0.8, 1.5, 9.94, 14, 115.4].map(cmWord), ["8 mm", "1.5 cm", "9.9 cm", "14 cm", "115 cm"]);
  assert.equal(cmWord(null), "no size");
});

test("the line-up is true to scale, and the smallest thing is still there to see", () => {
  const rows = [{ id: "A", name: "Amma", kind: "person", cm: 160, source: "set" }, { id: "M", name: "Mili", kind: "person", cm: 115, source: "guessed" },
    { id: "L", name: "The paper lantern", kind: "object", cm: 20, source: "set" }, { id: "T", name: "Tara", kind: "person", cm: 1.5, source: "set" }, { id: "Z", name: "The zib", kind: "object", cm: null, source: "" }];
  const b = bars(rows, 160);
  assert.deepEqual(b.map((x) => [x.id, x.px, x.guess]), [["A", 160, false], ["M", 115, true], ["L", 20, false], ["T", 2, false]]);
  assert.deepEqual(bars([], 160), []);
});

test("the Library's button says how many sizes there are to look at", () => {
  assert.equal(sizesLabel({ checks: [{}, {}] }), "Sizes (2)");
  assert.equal(sizesLabel({ checks: [] }), "Sizes");
  assert.equal(sizesLabel(undefined), "Sizes");
});
