import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../../web/cs/scene_logic.js";
import { STEPS, stepState, nextHint } from "../../web/cs/steps.js";

const lib = () => ({
  assets: {
    PL_CAVE: { id: "PL_CAVE", type: "plate", name: "cave", location: "cave", light: "night", status: "draft", locked: false, approved_version: null,
      versions: [{ version: 1, status: "draft", file: "a.png", checks: [{ level: "warn", text: "small image" }, { level: "info", text: "by eye" }] }] },
    PL_CAVE_DAWN: { id: "PL_CAVE_DAWN", type: "plate", name: "cave dawn", location: "cave", light: "dawn", status: "approved", locked: true, approved_version: 2,
      versions: [{ version: 1, status: "draft" }, { version: 2, status: "approved" }] },
    OB_LAMP: { id: "OB_LAMP", type: "object", name: "lamp", status: "to_generate", versions: [] },
    CH_ANJANA: { id: "CH_ANJANA", type: "character", name: "Anjana", status: "approved", locked: false, approved_version: 1, versions: [{ version: 1, status: "approved" }] },
  },
});

test("scenes: plate choice prefers the same light, readiness lists what is missing", () => {
  const l = lib();
  assert.equal(L.plateFor({ location: "cave", light: "dawn" }, l), "PL_CAVE_DAWN");
  assert.equal(L.plateFor({ location: "cave", light: "storm" }, l), "PL_CAVE");
  assert.equal(L.plateFor({ location: "ledge" }, l), null);
  const sc = { location: "cave", light: "dawn", objects: ["OB_LAMP"], characters: [{ asset: "CH_ANJANA" }, { asset: "CH_NOPE" }], continuity: { use: "reference" } };
  const r = L.readiness(sc, l);
  assert.equal(r.ready, false);
  assert.deepEqual(r.block, ["OB_LAMP has no approved image (to_generate)", "CH_NOPE is not in the library",
    "continuity is on but no frame from the previous scene has been taken yet"]);
  assert.deepEqual(r.warn, ["CH_ANJANA is approved but not locked"]);
  assert.deepEqual(L.readiness({}, l).block, ["no place set for this scene"]);
});

test("scenes: slot order moves, budget notes, ids, lists", () => {
  assert.deepEqual(L.moveSlot(["a", "b", "c"], 2, 0), ["c", "a", "b"]);
  assert.deepEqual(L.moveSlot(["a", "b"], 0, 5), ["a", "b"]);
  assert.equal(L.budgetNote(5), null);
  assert.equal(L.budgetNote(6).level, "warn");
  assert.equal(L.budgetNote(10).level, "fail");
  assert.equal(L.suggestId("object", "clay lamp"), "OB_CLAY_LAMP");
  assert.equal(L.suggestId("plate", "PL_CAVE"), "PL_CAVE");
  assert.deepEqual(L.toggleIn(["OB_A"], "OB_B", true), ["OB_A", "OB_B"]);
  assert.deepEqual(L.toggleIn([{ asset: "CH_A" }], "CH_B", true), [{ asset: "CH_A" }, { asset: "CH_B" }]);
  assert.deepEqual(L.toggleIn([{ asset: "CH_A" }, { asset: "CH_B" }], "CH_A", false), [{ asset: "CH_B" }]);
  assert.deepEqual(L.checkLines(lib().assets.PL_CAVE.versions[0]), ["Note: small image"]);
  const rows = L.slotRows({ references: [{ slot: 1, asset: "PL_CAVE_DAWN", role: "location" }, { slot: 2, asset: "OB_LAMP", role: "prop" }] }, lib());
  assert.deepEqual(rows.map((x) => [x.slot, x.label, x.ok]), [[1, "Place", true], [2, "Object", false]]);
});

test("scenes step: after World, optional for projects that do not use it", () => {
  assert.deepEqual(STEPS.slice(2, 5).map((s) => s.id), ["world", "scenes", "story"]);
  const p = { outline: { logline: "x" }, scenes: [{ id: 1 }], shots: [], cast: [], world: [] };
  assert.equal(stepState(p).scenes.done, true); // no scene has a place: nothing to do here
  p.scenes[0].location = "cave";
  p.library = lib();
  assert.equal(stepState(p).scenes.done, false);
  assert.equal(stepState(p).scenes.todo, 1);
  const n = nextHint(p, "scenes");
  assert.equal(n.step, "scenes");
  assert.match(n.text, /Finish the images of 1 scene/);
});

test("milestone 4: recipe choice builds on approved related images", () => {
  const l = lib();
  const dawn = { id: "PL_CAVE_STORM", type: "plate", location: "cave", versions: [] };
  l.assets.PL_CAVE_STORM = dawn;
  assert.deepEqual(L.relatedOf(l, dawn), ["PL_CAVE_DAWN"]); // only APPROVED plates of the same place
  assert.equal(L.recipeChoices(l, dawn).def, "plate_variant");
  const ledge = { id: "PL_LEDGE", type: "plate", location: "ledge", versions: [] };
  l.assets.PL_LEDGE = ledge;
  assert.equal(L.recipeChoices(l, ledge).def, "master_plate");
  const soaked = { id: "CH_ANJANA_WET", type: "character", versions: [] };
  assert.equal(L.recipeChoices(l, soaked).def, "character_state");
  assert.deepEqual(L.recipeChoices(l, l.assets.CH_ANJANA).list, ["character_sheet", "character_state", "face_closeup", "edit"]);
  assert.equal(L.recipeChoices(l, l.assets.CH_ANJANA).def, "edit");
});
