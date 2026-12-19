// Wave 1 (2026-11-20): the continuity part of Edit the shot (web/ads/page_logic.js). Pure: no page, no server.
import test from "node:test";
import assert from "node:assert/strict";
import { SIDE_CHOICES, baseOf, continuityRows, continuityFields } from "../../web/ads/page_logic.js";

const lib = {
  PL_ROOF: { name: "Flat Rooftop, dusk", kind: "place" },
  CH_MEERA: { name: "Meera", kind: "person" },
  CH_DADU: { name: "Dadu", kind: "person" },
  CH_DADU_KNEELING: { name: "Dadu", kind: "person", base: "CH_DADU" },
  OB_KITE: { name: "Red paper kite", kind: "object" },
};
const shot = {
  uses: [{ item: "PL_ROOF", role: "place", job: "" }, { item: "CH_MEERA", role: "person", job: "" }, { item: "CH_DADU_KNEELING", role: "person", job: "", exit: true },
    { item: "OB_KITE", role: "object", job: "its left wing torn" }, { item: "GONE", role: "object", job: "" }],
  sides: { CH_MEERA: "left", CH_DADU: "right" }, looks: { CH_MEERA: "toward Dadu" },
};

test("the side choices are not said, left and right", () => {
  assert.deepEqual(SIDE_CHOICES.map((c) => c[0]), ["", "left", "right"]);
  assert.equal(baseOf(lib, "CH_DADU_KNEELING"), "CH_DADU");
  assert.equal(baseOf(lib, "CH_MEERA"), "CH_MEERA");
});

test("one row for each person and thing in the shot, read by the folder's base", () => {
  const rows = continuityRows(shot, lib);
  assert.deepEqual(rows.map((r) => [r.id, r.kind, r.side, r.look, r.state, r.ends]), [
    ["CH_MEERA", "person", "left", "toward Dadu", "", false],
    ["CH_DADU_KNEELING", "person", "right", "", "", true],
    ["OB_KITE", "object", "", "", "its left wing torn", false],
  ]);
  assert.deepEqual(continuityRows({ uses: [] }, lib), []);
});

test("what is sent: sides and looks for people, a state for things, whose state ends, the line mark", () => {
  const rows = continuityRows(shot, lib);
  rows[0].look = "  frame right ";
  rows[2].state = " mended ";
  rows[2].ends = true;
  assert.deepEqual(continuityFields(rows, true), {
    sides: { CH_MEERA: "left", CH_DADU_KNEELING: "right" }, looks: { CH_MEERA: "frame right", CH_DADU_KNEELING: "" },
    states: { OB_KITE: "mended" }, ends: ["CH_DADU_KNEELING", "OB_KITE"], crosses_line: true,
    // facing, view and path (2026-11-20, tests/js/ads_refclip2.test.mjs): sent empty when nothing is said, which clears them
    facing: { CH_MEERA: "", CH_DADU_KNEELING: "" }, views: { CH_MEERA: "", CH_DADU_KNEELING: "" }, paths: { CH_MEERA: "", CH_DADU_KNEELING: "", OB_KITE: "" },
    // what each hand holds (2026-11-20, tests/js/ads_detail.test.mjs): sent empty when nothing is chosen, which clears it
    hands: { CH_MEERA: { right: "", left: "" }, CH_DADU_KNEELING: { right: "", left: "" } },
  });
  assert.equal(continuityFields([], 0).crosses_line, false);
});
