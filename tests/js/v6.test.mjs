import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as L from "../../web/cs/prompting_logic.js";

const D = JSON.parse(readFileSync(new URL("../../web/cs/prompting_data.json", import.meta.url), "utf8"));

test("v6 auto aperture follows shot size, establishing wides go to f/16", () => {
  const A = { aperture: "auto" };
  assert.deepEqual(L.resolveAperture(D, { ...A, size: "CU" }), ["f/2", "auto"]);
  assert.deepEqual(L.resolveAperture(D, { ...A, size: "MS" }), ["f/2.8", "auto"]);
  assert.deepEqual(L.resolveAperture(D, { ...A, size: "WS" }), ["f/8", "auto"]);
  assert.deepEqual(L.resolveAperture(D, { ...A, size: "WS", function: "establish" }), ["f/16", "auto"]);
  assert.deepEqual(L.resolveAperture(D, { size: "CU" }), [null, "off"]);
  assert.deepEqual(L.resolveAperture(D, { size: "EWS", aperture: "f/1.4" }), ["f/1.4", "manual"]);
  assert.deepEqual(L.resolveAperture(D, { size: "CU", aperture: "off" }), [null, "off"]);
  assert.deepEqual(L.resolveAperture(D, A), [null, "auto"]);
});
test("v6 atmosphere + backlight phrases and faces stay clear", () => {
  assert.equal(L.atmospherePhrase(D, { atmosphere: "none" }), "");
  assert.match(L.atmospherePhrase(D, { atmosphere: "none", backlight: true }), /^backlit/);
  assert.match(L.atmospherePhrase(D, { atmosphere: "sparks_embers", backlight: true }), /backlit by the fire/);
  assert.match(L.atmospherePhrase(D, { atmosphere: "smoke" }, true), /faces stay clear/);
});
test("v6 preview and summary match the server wording", () => {
  const s = { size: "MS", aperture: "auto", atmosphere: "thin_haze", backlight: true, light_preset: "golden_hour", cast: [{ id: "a" }] };
  const t = L.lookPreview(D, s);
  assert.ok(t.startsWith("shot at f/2.8"));
  assert.ok(t.includes("golden-hour") && t.includes("from behind the subject") && t.includes("faces stay clear"));
  assert.equal(L.lookSummary(D, s), "f/2.8 auto · thin haze, backlit · golden hour");
  assert.equal(L.lookPreview(D, {}), "");
  assert.equal(L.autoApertureLabel(D, { size: "EWS" }), "Auto: f/16 for this shot size");
});
test("v6 drawer and planner wire the look controls", () => {
  const dr = readFileSync(new URL("../../web/cs/drawer.js", import.meta.url), "utf8");
  assert.ok(dr.includes("lookSection(") && dr.includes("/cs/api/prompt_formula") && dr.includes("Light from behind"));
  const pl = readFileSync(new URL("../../web/cs/planner_ui.js", import.meta.url), "utf8");
  assert.ok(pl.includes("look: lookOf()") && pl.includes("look_summary"));
});
