// AI Director Studio: the Library's words on the pages. The hints of the Edit dialog, the notes on the words, the frame of a
// Location and characters picture, and Make all's rows (web/ads/words_logic.js), and that the pages use them.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { hintFor, BOX_HINT, countWords, wordsWord, chosenLine, chosenRows, groupNotes, noteCount, frameBody, orderWarnings, namedNotGiven, rowExtras, anyNotes, SIZES } from "../../web/ads/words_logic.js";

const ADS = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "web", "ads");
const src = (f) => readFileSync(join(ADS, f), "utf8");

test("countWords counts what is typed", () => {
  assert.equal(countWords(""), 0);
  assert.equal(countWords(null), 0);
  assert.equal(countWords("  a low stone well,\n its rim worn smooth  "), 8);
  assert.equal(wordsWord(1), "1 word");
  assert.equal(wordsWord(120), "120 words");
});

test("each kind gets its own hint, and none asks for one sentence", () => {
  const [person, place, thing] = [hintFor("person"), hintFor("place"), hintFor("object")];
  assert.notEqual(person, place); assert.notEqual(place, thing); assert.notEqual(person, thing);
  for (const t of [person, place, thing]) assert.doesNotMatch(t, /One sentence/i);
  assert.match(person, /About 100 to 200 words/);
  assert.match(place, /Keep people, the hour and the camera out of it/);
  assert.match(thing, /Keep people's names out of it/);
  assert.match(BOX_HINT.close, /No prompt uses it yet/);
  // the page reads the hints from here: the old one-sentence hint is gone from the Edit dialog
  const lib = src("library.js");
  assert.doesNotMatch(lib, /One sentence of what is there/);
  assert.match(lib, /hintFor\(it\.kind\)/);
  assert.match(lib, /SHORT: short\.value/);
  assert.match(lib, /fields\.view = view\.value; fields\.light_here = lightHere\.value/);
});

test("groupNotes puts the film-wide note first and keeps Library order", () => {
  const wn = { CH_B: [{ rule: "thin", text: "b thin", where: "CH_B" }], "": [{ rule: "look", text: "the look", where: "look" }], PL_A: [{ rule: "hour", text: "a hour", where: "PL_A" }, { rule: "light", text: "a light", where: "PL_A" }] };
  const g = groupNotes(wn, { PL_A: "Yard", CH_B: "Mira" }, ["PL_A", "OB_X", "CH_B"]);
  assert.deepEqual(g.map((x) => x.id), ["", "PL_A", "CH_B"]);
  assert.equal(g[0].name, "The film's look");
  assert.equal(g[1].name, "Yard");
  assert.equal(g[1].notes.length, 2);
  assert.deepEqual(groupNotes({ CH_B: wn.CH_B }, {}).map((x) => x.id), ["CH_B"]);
  assert.deepEqual(groupNotes(null), []);
  assert.equal(noteCount(wn), 4);
  assert.equal(noteCount(undefined), 0);
});

test("what the planner chose is said, in the Library and on the plan", () => {
  assert.equal(chosenLine(["seen from the gate", " blue door "]), "Chosen by the planner when the film was planned: seen from the gate; blue door");
  assert.equal(chosenLine([]), "");
  assert.equal(chosenLine(undefined), "");
  assert.deepEqual(chosenRows({ Meenal: ["nose stud on the left", "bare feet"], Yard: [] }), [["Meenal", "nose stud on the left; bare feet"]]);
  assert.match(src("story.js"), /Chosen by the planner, not in your script/);
});

test("frameBody leaves out empty fields, keeps the plan's angle and sends the size in capitals", () => {
  assert.equal(frameBody({ frame: {} }), null);
  assert.equal(frameBody({}), null);
  assert.equal(frameBody({ frame: { size: "", camera: "  ", light: "" } }), null);
  assert.deepEqual(frameBody({ frame: { size: "mws", angle: "slightly low, looking up", camera: " inside the cave ", light: "" } }),
    { size: "MWS", angle: "slightly low, looking up", camera: "inside the cave" });
  assert.deepEqual(SIZES, ["EWS", "WS", "MWS", "MS", "MCU", "CU", "ECU"]);
});

test("orderWarnings puts who is not one of the pictures first, then the words, then sizes", () => {
  const size = "No size is set for Kesari, so the picture cannot be told how big Kesari is beside the others: Library, Sizes.";
  const words = "The wording does not say where Anjana is in the frame. Say it.";
  const close = "Say how close the camera is: choose a size under The frame.";
  const who = "The words name Kesari, who is not one of the pictures this is made from, so the engine will draw its own Kesari. Tick Kesari under People, or take the name out of the words.";
  assert.deepEqual(orderWarnings([size, words, close, who]), [who, words, close, size]);
  assert.deepEqual(orderWarnings(undefined), []);
});

test("a person the words name who has an approved picture can be added with one press", () => {
  const lib = {
    CH_K: { id: "CH_K", kind: "person", name: "Kesari", approved: 1, versions: [{ n: 1, file: "media/k.png" }] },
    CH_C: { id: "CH_C", kind: "person", name: "Child", approved: null, versions: [] },
  };
  const w = (n) => `The words name ${n}, who is not one of the pictures this is made from, so the engine will draw its own ${n}. Tick ${n} under People.`;
  assert.deepEqual(namedNotGiven([w("Kesari"), w("Child"), "Something else."], lib, []), [{ id: "CH_K", name: "Kesari" }]);
  assert.deepEqual(namedNotGiven([w("Kesari")], lib, ["CH_K"]), []);
  // the run card asks again with the frame and who was added, and sends them with the run only as the card took them
  const lib_js = src("library.js");
  assert.match(lib_js, /q\.set\("frame", JSON\.stringify\(frameBody\(m\)\)\)/);
  assert.match(lib_js, /if \(pl && pl\.frame && frameBody\(m\)\) out\.frame = frameBody\(m\)/);
  assert.match(lib_js, /if \(pl && pl\.blocking && m\.placed\) out\.placed = true/);
  assert.match(lib_js, /frame: \{\}, placed: false, added: \[\]/);
});

test("Make all's rows say what to look at and who was added", () => {
  assert.deepEqual(rowExtras({ notes: 2, added: [{ id: "CH_K", name: "Kesari" }, { id: "CH_C", name: "Child" }] }), { look: "2 to look at", added: "with Kesari and Child, named in its words" });
  assert.deepEqual(rowExtras({ notes: 0 }), { look: "", added: "" });
  assert.equal(rowExtras({ notes: 1, added: [{ id: "a", name: "A" }, { id: "b", name: "B" }, { id: "c", name: "C" }] }).added, "with A, B and C, named in its words");
  assert.equal(anyNotes([{ ready: true, notes: 0 }, { ready: false, notes: 3 }]), false);
  assert.equal(anyNotes([{ ready: true, notes: 1 }]), true);
  const auto = src("auto.js");
  assert.match(auto, /rowExtras\(i\)/);
  assert.match(auto, /const ids = selected\(\)\.map\(i => i\.id\)/);
  assert.match(auto, /confirm: r\.confirm, ids, rev: r\.rev/);
});

test("a place's Edit dialog says which words its pictures use", async () => {
  const { placeWordsLine } = await import("../../web/ads/words_logic.js");
  assert.equal(typeof placeWordsLine, "function");
  const shared = "A shallow rock cave in a forest.";
  assert.match(placeWordsLine(false, "Wide cinematic shot, No people.", shared), /use the film's shared words for this place \(Story, Look and places\), not this box/);
  assert.match(placeWordsLine(true, "A low rock mouth at dawn.", shared), /use the words in this box\. The film's shared words .* only when this box is empty/);
  assert.match(placeWordsLine(true, "", shared), /This box is empty, so .* use the film's shared words/);
  assert.equal(placeWordsLine(false, "Same words.", "Same words"), "The place's pictures and close stills use the words in this box.");
  assert.equal(placeWordsLine(false, "Only here.", ""), "The place's pictures and close stills use the words in this box.");
  const lib = src("library.js");
  assert.match(lib, /placeWordsLine\(\(S\.data\.own_words \|\| \[\]\)\.includes\(it\.id\)/);
});
