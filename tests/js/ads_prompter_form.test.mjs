// The Prompter's handbook tick sets the form Refine in the style writes (2026-11-20): the page's pure helpers.
import { test } from "node:test";
import assert from "node:assert/strict";
import { formOf, formWord, formDefault, tickLine, tickStart, FORM_WORD } from "../../web/ads/prompter_logic.js";

test("a prompt's form is read from MiniMax H3's field names, as the server reads it", () => {
  assert.equal(formOf("subject_definitions: <Subject 1> is ...\nsummary: [reference generation] ..."), "fields");
  assert.equal(formOf("For the target video, ...\n\nintegrated_multimodal_description: [Shot 1] ..."), "fields");
  assert.equal(formOf("Each reference picture has one job. <Picture 1> is the place.\n\nMake a 5-second wide shot."), "plain");
  assert.equal(formOf("The summary: a roof at dusk."), "plain");  // a field name only counts at the start of a line, with its colon
  assert.equal(formOf(""), "plain");
});

test("the words of each form, and where the tick starts", () => {
  assert.equal(formWord("fields"), "in MiniMax H3's fields");
  assert.equal(formWord("plain"), "in plain paragraphs");
  assert.equal(formWord(undefined), "");
  assert.deepEqual(Object.keys(FORM_WORD), ["fields", "plain"]);
  assert.equal(formDefault({ form_default: "plain" }), "plain");
  assert.equal(formDefault({ form_default: "fields" }), "fields");
  assert.equal(formDefault(null), "fields");  // ticked, as the handbook always was
});

test("the line under the tick says what Refine in the style will write for this clip", () => {
  assert.equal(tickLine("reference", true, ""), "Refine in the style writes MiniMax H3's fields, in MiniMax's order, with the handbook's staging and camera words.");
  assert.equal(tickLine("reference", false, ""), "Refine in the style writes plain paragraphs in a director's order, without the handbook.");
  assert.equal(tickLine("opening", true, ""), "This clip opens on a frame, and the Studio writes it in plain paragraphs only. The tick only adds the handbook.");
  for (const k of ["first_frame", "carry"]) {
    assert.equal(tickLine(k, false, ""), "This clip is written in MiniMax H3's fields only; the Studio has no plain form for it. The tick only adds the handbook.");
  }
  assert.ok(tickLine("reference", false, "No copy of the MiniMax H3 Promptor was found.").endsWith(" No copy of the MiniMax H3 Promptor was found."));
});

// the reviews of 966fff5
const FIELDS_TEXT = ["subject_definitions: <Subject 1> is Dadu.", "summary: [reference generation] a roof at dusk."].join("\n");
const PLAIN_TEXT = "Each reference picture has one job. <Picture 1> is the place.";

test("the tick starts at the form of the wording in the box, when the clip has that form", () => {
  const ref = (d) => ({ forms: ["fields", "plain"], form_default: d, form_kind: "reference" });
  assert.equal(tickStart(ref("plain"), FIELDS_TEXT), true);  // an accepted prompt in the fields on a film set to plain paragraphs
  assert.equal(tickStart(ref("fields"), PLAIN_TEXT), false);
  assert.equal(tickStart(ref("plain"), PLAIN_TEXT), false);
  assert.equal(tickStart(ref("fields"), FIELDS_TEXT), true);
  // a clip with one form starts ticked, whatever its form: the tick only adds the handbook there
  assert.equal(tickStart({ forms: ["plain"], form_default: "plain", form_kind: "opening" }, PLAIN_TEXT), true);
  assert.equal(tickStart({ forms: ["fields"], form_default: "fields", form_kind: "first_frame" }, FIELDS_TEXT), true);
  assert.equal(tickStart(null, ""), true);
  assert.equal(tickStart({ form_default: "plain" }, FIELDS_TEXT), false);  // no forms listed: the film's setting
});

test("with no copy of the Promptor the line names no handbook words, and a one-form clip says the tick changes nothing", () => {
  const why = "No copy of the MiniMax H3 Promptor was found. The Prompter works from its own rules.";
  assert.equal(tickLine("reference", true, why), `Refine in the style writes MiniMax H3's fields, in MiniMax's order. ${why}`);
  assert.equal(tickLine("reference", false, why), `Refine in the style writes plain paragraphs in a director's order, without the handbook. ${why}`);
  assert.equal(tickLine("opening", true, why), `This clip opens on a frame, and the Studio writes it in plain paragraphs only. The tick changes nothing for this clip. ${why}`);
  for (const k of ["first_frame", "carry"]) {
    assert.equal(tickLine(k, true, why), `This clip is written in MiniMax H3's fields only; the Studio has no plain form for it. The tick changes nothing for this clip. ${why}`);
  }
});
