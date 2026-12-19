// 2026-11-20: a reference clip in plain paragraphs, facing, view and path in Edit the shot, the three-view sheet's row
// on the run card (web/ads/page_logic.js, web/ads/refclip_logic.js). Pure: no page, no server.
import test from "node:test";
import assert from "node:assert/strict";
import { FACING_WORDS, VIEW_WORDS, FACING_HELP, VIEW_HELP, PATH_HELP, continuityRows, continuityFields } from "../../web/ads/page_logic.js";
import { REF_FORMS, REF_FORM_HELP, refRows } from "../../web/ads/refclip_logic.js";

const lib = { PL_ROOF: { name: "Flat Rooftop, dusk", kind: "place" }, CH_DADU: { name: "Dadu", kind: "person" }, CH_DADU_SHEET: { name: "Dadu", kind: "person", base: "CH_DADU" },
  OB_POT: { name: "Small tin glue pot", kind: "object" } };

test("the facing and view words are the server's, and the help says them in plain words", () => {
  assert.deepEqual(FACING_WORDS, ["frame left", "frame right", "toward the camera", "away from the camera"]);
  assert.deepEqual(VIEW_WORDS, ["front", "three-quarter", "side", "back", "three-quarter back"]);
  for (const w of [FACING_HELP, VIEW_HELP, PATH_HELP, REF_FORM_HELP]) assert.ok(!/\b(unlock|cinematic|epic)\b/i.test(w));
  assert.ok(FACING_HELP.includes("away from the camera then frame left"));
});

test("facing, view and path are read by the folder's base and sent for each row", () => {
  const sh = { uses: [{ item: "PL_ROOF", role: "place" }, { item: "CH_DADU_SHEET", role: "person", job: "" }, { item: "OB_POT", role: "object", job: "" }],
    facing: { CH_DADU: "away from the camera then frame left" }, views: { CH_DADU: "back then three-quarter" }, paths: { CH_DADU: "climbs the steps away from the camera" } };
  const rows = continuityRows(sh, lib);
  assert.deepEqual(rows.map((r) => [r.id, r.facing, r.view, r.path]), [
    ["CH_DADU_SHEET", "away from the camera then frame left", "back then three-quarter", "climbs the steps away from the camera"], ["OB_POT", "", "", ""]]);
  rows[1].path = " swings in his hand ";
  const f = continuityFields(rows, false);
  assert.deepEqual([f.facing, f.views, f.paths], [{ CH_DADU_SHEET: "away from the camera then frame left" }, { CH_DADU_SHEET: "back then three-quarter" },
    { CH_DADU_SHEET: "climbs the steps away from the camera", OB_POT: "swings in his hand" }]);
});

test("the prompt form is plain paragraphs first, and a sheet says what it gives", () => {
  assert.deepEqual(REF_FORMS.map((x) => x[0]), ["plain", "sections"]);
  const rows = refRows({ refs: [{ k: 2, name: "Dadu", n: 1, file: "a.png", role: "person", sheet: "person" }, { k: 3, name: "Pot", n: 1, file: "b.png", role: "object", sheet: "thing" }] });
  assert.deepEqual(rows.map((r) => r.meta), ["Three-view sheet: the face and costume close, from the front and from behind", "Three-view sheet: its shape and colours in three-quarter view, from the front and from behind"]);
});
