// AI Director Studio: Story > Look and places > Choose a style (web/ads/words_logic.js), and that the dialog uses it.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { styleChoices, styleLine, lookChoice, lookAfterChoice, prompterNote, STYLE_HELP } from "../../web/ads/words_logic.js";

const ADS = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "web", "ads");

test("the select lists the film's own words first, then every style by name", () => {
  const styles = [{ slug: "quiet_hours", name: "Quiet Hours anime" }, { slug: "ink_wash", name: "Ink wash" }];
  assert.deepEqual(styleChoices(styles), [["", "No style chosen: the film's own words"], ["quiet_hours", "Quiet Hours anime"], ["ink_wash", "Ink wash"]]);
  assert.deepEqual(styleChoices(null), [["", "No style chosen: the film's own words"]]);
  assert.equal(styleLine({ description: " Soft washes. " }), "Soft washes.");
  assert.equal(styleLine(null), "");
  assert.match(STYLE_HELP, /Nothing is made until you press Make\.$/);
});

test("Save sends the style only when the choice changed", () => {
  assert.deepEqual(lookChoice("", "", {}), {});  // a film that never chose one sends nothing new: it stays as it was
  assert.deepEqual(lookChoice("quiet_hours", "moonlit_night", { style: "quiet_hours", style_variant: "moonlit_night" }), {});
  assert.deepEqual(lookChoice("quiet_hours", "rainy_day", { style: "quiet_hours", style_variant: "moonlit_night" }), { look_style: "quiet_hours", look_variant: "rainy_day" });
  assert.deepEqual(lookChoice("ink_wash", "misty_day", {}), { look_style: "ink_wash", look_variant: "misty_day" });
  assert.deepEqual(lookChoice("", "x", { style: "ink_wash" }), { look_style: "", look_variant: "" });
});

test("the look dialog has the style select with its name and help, and sends the choice with the words", () => {
  const story = readFileSync(join(ADS, "story.js"), "utf8");
  assert.match(story, /"aria-label": "Choose a style for the film"/);
  assert.match(story, /"Choose a style"\), h\("span", \{ cls: "ads-select" \}, styleSel, icon\("down", 14\)\), about\)/);  // the line is the field's help
  assert.match(story, /"aria-describedby": "ads-style-about"/);
  assert.match(story, /id: "ads-style-about"/);
  assert.match(story, /\.\.\.lookChoice\(pick\.style, pick\.variant, set\), style: look\.value/);
  assert.match(story, /look\.value = lookAfterChoice\(look\.value, own, prev, st\);/);
});

test("the line under the select leaves out the lighting names and the closing filler", () => {
  const d = "Soft washes on white paper. Lighting: Morning or Evening. Usable for any scene, character or environment.";
  assert.equal(styleLine({ description: d }), "Soft washes on white paper.");
});

test("trying styles never loses the film's own words or words typed in the box", () => {
  const own = "My own pencil look.", ink = { slug: "ink_wash", film_look: "Ink wash words." }, qh = { slug: "quiet_hours", film_look: "Quiet words." };
  assert.equal(lookAfterChoice(own, own, null, ink), "Ink wash words.");  // untouched: the style's words come in
  assert.equal(lookAfterChoice("Ink wash words.", own, ink, qh), "Quiet words.");  // still the last style's words: replaced
  assert.equal(lookAfterChoice("Ink wash words.", own, ink, null), own);  // back to "No style chosen": the film's own words again
  assert.equal(lookAfterChoice("Ink wash words, softer.", own, ink, qh), "Ink wash words, softer.");  // typed in: kept
  assert.equal(lookAfterChoice("Ink wash words, softer.", own, ink, null), "Ink wash words, softer.");
  assert.equal(lookAfterChoice("", "", null, qh), "Quiet words.");
});

test("the look dialog says when the Prompter starts with another style", () => {
  const styles = [{ slug: "quiet_hours", name: "Quiet Hours anime" }];
  assert.equal(prompterNote({ style: "ink_wash", prompter: { style: { slug: "ink_wash" } } }, styles), "");
  assert.equal(prompterNote({}, styles), "");
  assert.match(prompterNote({ style: "ink_wash", prompter: { style: { slug: "quiet_hours" } } }, styles), /^The Prompter starts this film's shots with Quiet Hours anime\./);
});
