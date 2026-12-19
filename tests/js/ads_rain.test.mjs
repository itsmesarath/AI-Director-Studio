import test from "node:test";
import assert from "node:assert/strict";
import { KINDS, kindOf, MATERIALS, hasMaterial, setMaterial, inFront, rainSettings, newShape, addPoint, movePoint, removePoint, removeShape, setKind, mapProblem, sameMap, carried, pathOf, setting, progress, cardState, STATE_WORDS, MAX_SHAPES, MAX_POINTS,
  USES_WORDS, visionLine, visionNotes, previewAllowed, mapShownAt, cardView, CUT_UNCHECKED_WORDS } from "../../web/ads/rain_logic.js";
import { arrivalOf, runLabel } from "../../web/ads/runs_logic.js";

const empty = () => ({ v: 1, width: 544, height: 960, shapes: [] });

test("every kind has its own line pattern, so one accent colour is enough", () => {
  // Phase B added Water (standing water), in the server's order
  assert.deepEqual(KINDS.map((k) => k.id), ["dry", "front", "roof", "ground", "water", "drips", "moving"]);
  assert.equal(new Set(KINDS.map((k) => k.dash)).size, KINDS.length);
  for (const k of KINDS) assert.ok(k.word && k.help);
  assert.equal(kindOf("nope").id, "dry");
});

test("Dry and Roof say what Rain passes in front does to them", () => {
  // Phase B review: with the switch on (the default) the nearer rain crosses a dry space and a roof, so neither may promise "no rain"
  for (const id of ["dry", "roof"]) assert.match(kindOf(id).help, /With Rain passes in front on, the nearer rain still crosses it\./);
  assert.doesNotMatch(kindOf("dry").help, /No rain falls/);
});

test("shapes are added, edited and taken out, inside the frame and within the limits", () => {
  const m = empty(), s = newShape(m, "ground");
  assert.equal(s.id, "s1");
  addPoint(m, s, -5, 2000);
  assert.deepEqual(s.points[0], [0, 960]);
  addPoint(m, s, 10.26, 20);
  movePoint(m, s, 1, 600, 5);
  assert.deepEqual(s.points[1], [544, 5]);
  removePoint(s, 0);
  assert.equal(s.points.length, 1);
  const hand = newShape(m, "moving", 14);
  assert.equal(hand.at_f, 14);
  setKind(hand, "front");
  assert.equal(hand.at_f, undefined);
  assert.equal(hand.label, "In front");
  removeShape(m, "s1");
  assert.equal(newShape(m, "dry").id, "s3");  // never a number another shape still has
  const full = empty();
  for (let i = 0; i < MAX_SHAPES; i++) newShape(full, "dry");
  assert.equal(newShape(full, "dry"), null);
  const one = newShape(empty(), "dry");
  for (let i = 0; i < MAX_POINTS; i++) assert.ok(addPoint(empty(), one, i, i));
  assert.equal(addPoint(empty(), one, 1, 1), false);
});

test("a name typed by the owner stays when the kind changes", () => {
  const m = empty(), s = newShape(m, "ground");
  s.label = "Platform";
  setKind(s, "roof");
  assert.equal(s.label, "Platform");
});

test("a map says what is missing", () => {
  const m = empty();
  assert.match(mapProblem(m), /at least one shape/);
  const s = newShape(m, "roof");
  addPoint(m, s, 1, 1);
  assert.match(mapProblem(m), /three points/);
  addPoint(m, s, 9, 1); addPoint(m, s, 9, 9);
  assert.equal(mapProblem(m), "");
  assert.ok(sameMap(m, JSON.parse(JSON.stringify(m))));
  assert.ok(!sameMap(m, empty()));
});

test("the map follows the measured path, a shape's own when it has one", () => {
  const cam = { path: [[[1, 0, 0], [0, 1, 0]], [[1, 0, 10], [0, 1, -5]]], surfaces: { roof: [[[1, 0, 0], [0, 1, 0]], [[2, 0, 0], [0, 2, 0]]] } };
  assert.deepEqual(carried(pathOf(cam, "post"), 1, [3, 4]), [13, -1]);
  assert.deepEqual(carried(pathOf(cam, "roof"), 1, [3, 4]), [6, 8]);
  assert.deepEqual(carried(pathOf(cam, "post"), 99, [3, 4]), [13, -1]);
  assert.deepEqual(carried(pathOf(null, "post"), 1, [3, 4]), [3, 4]);
});

test("a setting is a number from 0 to 2", () => {
  assert.equal(setting("1.26"), 1.3);
  assert.equal(setting(5), 2);
  assert.equal(setting(-1), 0);
  assert.equal(setting("x"), 1);
});

test("a ground says what it is made of; other kinds never carry it, and old maps without it still work", () => {
  assert.deepEqual(MATERIALS.map((m) => m.id), ["", "plants", "earth", "stone"]);
  assert.ok(hasMaterial("ground") && !hasMaterial("water") && !hasMaterial("roof"));
  const m = { v: 1, width: 544, height: 960, shapes: [] }, g = newShape(m, "ground");
  assert.equal(g.material, undefined);  // left to the picture
  assert.ok(setMaterial(g, "stone"));
  assert.equal(g.material, "stone");
  assert.equal(setMaterial(g, "lava"), false);
  assert.equal(g.material, "stone");
  assert.ok(setMaterial(g, ""));
  assert.equal("material" in g, false);
  setMaterial(g, "plants");
  setKind(g, "water");
  assert.equal("material" in g, false);
  assert.equal(setMaterial(g, "earth"), false);
  const old = { v: 1, width: 544, height: 960, shapes: [{ id: "a9", kind: "ground", label: "Path", points: [[0, 0], [9, 0], [9, 9]] }] };
  assert.equal(mapProblem(old), "");
  assert.equal(kindOf("water").word, "Water");
});

test("Rain passes in front is on unless turned off, and is sent with the settings", () => {
  assert.equal(inFront(undefined), true);
  assert.equal(inFront({ amount: 1, wind: 1, splashes: 1 }), true);  // settings kept before the switch existed
  assert.equal(inFront({ in_front: false }), false);
  assert.deepEqual(rainSettings({ amount: "1.5", wind: "", splashes: "0.4", front: false }), { amount: 1.5, wind: 1, splashes: 0.4, in_front: false, cutout: true });  // Phase D: Cut people out is always sent
  assert.equal(rainSettings({ amount: 1, wind: 1, splashes: 1, front: true }).in_front, true);
});

test("progress is said in plain words", () => {
  assert.equal(progress({ status: "running", stage: "picture", done: 5, total: 10 }).word, "Reading the picture: 50%");
  assert.equal(progress({ status: "done" }), null);
  assert.deepEqual(progress({ status: "running", stage: "camera", done: 87, total: 174 }), { pct: 50, word: "Measuring the camera: 50%" });
  assert.equal(progress({ status: "running", stage: "drawing", done: 1, total: 2, stopping: true }).word, "Stopping");
  assert.equal(progress({ status: "running", stage: "finishing", done: 0, total: 0 }).word, "Finishing");
});

test("the card's state: running, blocked, no map, failed, ready", () => {
  assert.equal(cardState({}, { status: "running" }, ""), "running");
  assert.equal(cardState({ blocked: "ComfyUI is rendering." }, null, ""), "blocked");
  assert.equal(cardState({}, null, "Draw"), "no_map");
  assert.equal(cardState({}, { status: "failed", mode: "run" }, ""), "failed");
  assert.equal(cardState({}, { status: "failed", mode: "preview" }, ""), "ready");
  assert.equal(cardState({}, null, ""), "ready");
  for (const s of ["ready", "no_map", "running", "blocked", "failed"]) assert.ok(STATE_WORDS[s]);
});

test("a finished rain run arrives as a take of its shot", () => {
  assert.deepEqual(arrivalOf({ target: { kind: "rain", id: "S02" }, result: { shot: "S02", kind: "clip", n: 3 } }), { kind: "clip", shot: "S02", n: 3 });
  assert.equal(runLabel({ target: { kind: "rain", id: "S02" } }), "Rain on S02");
});

// ---------------------------------------------------------------- what the walk through the card found
import { settingProblem, canEdit, shownOn, pressOn, mergeSuggested, jobHere, cameraNotes, needsCameraWord, onScreen, DOUBLE_MS } from "../../web/ads/rain_logic.js";

test("a second press on the same point takes it out; a slow one or another point drags", () => {
  const s = { id: "s1", kind: "ground", points: [[0, 0], [9, 0], [9, 9], [0, 9]] };
  const last = { id: "s1", i: 2, t: 1000 };
  assert.deepEqual(pressOn({ point: 2, selected: s, last, now: 1000 + DOUBLE_MS - 1, f: 0 }), { do: "remove", i: 2 });
  assert.deepEqual(pressOn({ point: 2, selected: s, last, now: 1000 + DOUBLE_MS + 1, f: 0 }), { do: "drag", i: 2 });
  assert.deepEqual(pressOn({ point: 1, selected: s, last, now: 1001, f: 0 }), { do: "drag", i: 1 });
});

test("while a shape is being drawn a click over another shape is a point of it", () => {
  const s = { id: "s2", kind: "front", points: [[1, 1], [2, 2], [3, 1]] };
  assert.equal(pressOn({ other: "s1", selected: s, drawing: "s2", now: 0, f: 0 }).do, "add");
  assert.deepEqual(pressOn({ other: "s1", selected: s, drawing: null, now: 0, f: 0 }), { do: "select", id: "s1" });
  assert.equal(pressOn({ selected: s, drawing: null, now: 0, f: 0 }).do, "none");
});

test("a moving shape is drawn and edited on its own frame, the rest on frame 0", () => {
  const hand = { id: "h", kind: "moving", at_f: 60, points: [[1, 1], [2, 2], [3, 1]] }, roof = { id: "r", kind: "roof", points: [] };
  assert.ok(canEdit(hand, 60) && !canEdit(hand, 0) && canEdit(roof, 0) && !canEdit(roof, 5));
  assert.ok(shownOn(hand, 60) && !shownOn(hand, 61) && shownOn(roof, 61));
  assert.equal(pressOn({ selected: hand, drawing: "h", now: 0, f: 60 }).do, "add");
  assert.equal(pressOn({ selected: hand, drawing: "h", now: 0, f: 0 }).do, "wrong_frame");
  assert.equal(pressOn({ point: 0, selected: roof, now: 0, f: 4 }).do, "wrong_frame");
});

test("a suggestion is added beside what was drawn and never replaces it", () => {
  const mine = { id: "s1", kind: "ground", label: "Mine", points: [[0, 0], [9, 0], [9, 9]] };
  const map = { width: 100, height: 100, shapes: [mine] };
  const sug = { shapes: [{ id: "s1", kind: "front", label: "Anu", points: [[1, 1], [5, 1], [5, 5]] }, { id: "m1", kind: "moving", label: "Moved: check", at_f: 0, points: [[2, 2], [6, 2], [6, 6]] }] };
  assert.equal(mergeSuggested(map, sug), 2);
  assert.equal(map.shapes[0], mine);
  assert.equal(new Set(map.shapes.map((s) => s.id)).size, 3);
  assert.equal(mergeSuggested(map, sug), 0);
});

test("a blank box is a problem, never a zero", () => {
  assert.match(settingProblem([["Amount", ""]]), /Amount has to be/);
  assert.match(settingProblem([["Wind", "3"]]), /Wind has to be/);
  assert.match(settingProblem([["Amount", "0"]]), /no rain/);
  assert.equal(settingProblem([["Amount", "1"], ["Wind", "0"], ["Splashes", "0"]]), "");
  assert.equal(setting(""), 1);
});

test("another shot's run is not this card's", () => {
  const job = { status: "running", shot: "S02", take: 2 };
  assert.ok(jobHere(job, "S02", 2) && !jobHere(job, "S03", 2) && !jobHere(job, "S02", 1));
  assert.equal(cardState({}, job, "", false), "elsewhere");
  assert.equal(cardState({}, { status: "failed", mode: "run", shot: "S02", take: 2 }, "", false), "ready");
});

test("what the camera could not do is said, and a lost camera needs a word", () => {
  const c = { check: { lost_frames: 2, end_match: .8, warnings: ["Lost."] }, fallbacks: [{ id: "e", label: "Eave", why: "too little texture to measure on its own" }] };
  assert.deepEqual(cameraNotes(c), ["Lost.", "Eave: too little texture to measure on its own, so it follows the camera instead."]);
  assert.ok(needsCameraWord(c) && needsCameraWord({ check: { lost_frames: 0, end_match: .2 } }) && !needsCameraWord({ check: { lost_frames: 0, end_match: .9 } }) && !needsCameraWord(null));
});

test("labels and handles keep their size on screen", () => {
  const a = onScreen(768, 300);
  assert.ok(Math.abs(a.font * 300 / 768 - 13) < 1e-9 && Math.abs(a.handle * 300 / 768 - 7) < 1e-9);
});

// ---- Phase C: the vision step
test("the vision step's stages are said in plain words", () => {
  assert.equal(progress({ status: "running", stage: "masks", done: 20, total: 40 }).word, "Following the shapes: 50%");
  assert.equal(progress({ status: "running", stage: "depth", done: 0, total: 0 }).word, "Reading depth");
  assert.doesNotMatch(STATE_WORDS.running, /processor/);  // the graphics card may be used for a few minutes now
  assert.match(USES_WORDS, /graphics card for a few minutes/);
  assert.match(USES_WORDS, /ComfyUI always goes first/);
});

test("one line says what the vision step did or will do", () => {
  const card = (v) => ({ vision: { installed: true, on: true, masks: "to_make", depth: "to_make", ...v } });
  assert.match(visionLine(card({ installed: false }), null), /not installed, so the shapes follow the camera as before/);
  assert.match(visionLine(card({ on: false }), null), /^Vision is off/);
  assert.match(visionLine(card({ masks: "ready", depth: "ready" }), null), /ready for this map: the preview and the run use them/);
  assert.match(visionLine(card({ masks: "none", depth: "ready" }), null), /ready for this map/);
  assert.match(visionLine(card({}), null), /first, on the graphics card when it is free \(a few minutes\)/);
  const job = { status: "done", vision: { words: "The shapes were followed and the depth was read on the graphics card." } };
  assert.equal(visionLine(card({}), job), job.vision.words);
  assert.match(visionLine(card({}), { status: "running" }), /first, on the graphics card/);
});

test("the vision checks become warnings", () => {
  assert.deepEqual(visionNotes(null), []);
  const v = { checks: { frames: 174, flicker: { s3: { label: "Bench", use: false, low: 6 }, s4: { label: "Mira", use: true, low: 0 }, s5: { label: "Pool", use: false, low: 0, why: "it was lost in 30 of 175 frames" } },
    people_max: 9, people_frames: 2, preview: { compared: true, equal: false, frame: 50, max_diff: 4 }, depth_jitter_p95: 0.05 } };
  assert.deepEqual(visionNotes(v), [
    "Bench: its outline jumped in 6 of 174 frames, so it follows the camera instead.",
    "Pool: it was lost in 30 of 175 frames, so it follows the camera instead.",
    "Rain touched a person in 2 frames. Look at the preview.",
    "The run's frame 50 is not the preview you saw.",
    "The depth reading flickers; check far rain at the back.",
  ]);
  assert.deepEqual(visionNotes({ checks: { people_max: 2, preview: { compared: true, equal: true }, depth_jitter_p95: 0.01, flicker: {} } }), []);
  // lost for 20 frames, which also makes two jumps: the note says the loss, as the worker did
  assert.deepEqual(visionNotes({ checks: { frames: 59, flicker: { p: { label: "Arun", use: false, low: 2, lost: 20, why: "it was lost in 20 of 60 frames" } } } }),
    ["Arun: it was lost in 20 of 60 frames, so it follows the camera instead."]);
});

test("the vision notes say a cut in the take, a shape that came back as something else, and Dry carried with the roof", () => {
  const v = { checks: { frames: 123, roof_carried: ["Under the roof", "Drips edge"], flicker: {
    a1: { label: "Gazebo roof", use: true, low: 0, why: "" },
    w1: { label: "Pond", use: false, low: 0, why: "the take cuts to another shot at frame 70" },
    b2: { label: "Tea, near right", use: false, low: 3, lost: 10, hidden: 0, why: "it left the picture and something else came back in its place in 10 frames" } } } };
  assert.deepEqual(visionNotes(v), [
    "Pond: the take cuts to another shot at frame 70, so it follows the camera instead.",
    "Tea, near right: it left the picture and something else came back in its place in 10 frames, so it follows the camera instead.",
    "Under the roof and Drips edge: the camera could not be followed, so it moves with the roof.",
  ]);
  assert.deepEqual(visionNotes({ checks: { roof_carried: ["Dry", "Porch", "Drips"] } }),
    ["Dry, Porch and Drips: the camera could not be followed, so it moves with the roof."]);
  assert.deepEqual(visionNotes({ checks: { roof_carried: [] } }), []);
});

test("the payload carries the vision switch", async () => {
  const src = await import("node:fs").then((fs) => fs.readFileSync(new URL("../../web/ads/rain.js", import.meta.url), "utf8"));
  assert.match(src, /vision: vision\.checked/);
  assert.match(src, /Follow the shapes and read depth with the vision models/);
});

// ---- Phase C.3: a take that cuts to another shot
const CUT_WORDS = "This take cuts to another shot at frame 70. The rain map was drawn on the first shot, so rain cannot be laid past it. Make the take again as one shot.";
const cutCard = { blocked: "", cut: { checked: true, frame: 70, end: null, kind: "cut", by: "cpu", words: CUT_WORDS } };

test("a take with a cut cannot have rain added, and the card says why", () => {
  assert.equal(cardState(cutCard, null, ""), "cut");
  assert.equal(cardState(cutCard, { status: "running", shot: "S01", take: 4 }, "", true), "running");   // a run already out is still followed
  assert.equal(cardState({ blocked: "", cut: { checked: true, frame: null, words: "" } }, null, ""), "ready");
  assert.equal(cardState({ blocked: "" }, null, ""), "ready");                                            // a card from before the finder
  assert.ok(STATE_WORDS.cut);
});

test("a preview is allowed only before the cut", () => {
  assert.deepEqual(previewAllowed(cutCard, 69), { ok: true, words: "" });
  assert.deepEqual(previewAllowed(cutCard, 70), { ok: false, words: "Frame 70 is at or after the cut at frame 70: it is another shot, and the map was drawn on the first. Preview a frame before 70." });
  const fade = { cut: { checked: true, frame: 36, end: 54, kind: "dissolve", words: "x" } };
  assert.equal(previewAllowed(fade, 40).words, "Frame 40 is at or after the dissolve at frame 36: it is another shot, and the map was drawn on the first. Preview a frame before 36.");
  assert.equal(previewAllowed({ cut: { checked: true, frame: null } }, 150).ok, true);
  assert.equal(previewAllowed(null, 5).ok, true);
});

test("the map is not drawn past the cut", () => {
  assert.deepEqual(mapShownAt(cutCard, 69), { shown: true, words: "" });
  assert.deepEqual(mapShownAt(cutCard, 70), { shown: false, words: "Another shot from frame 70: the map is not carried past it." });
  assert.equal(mapShownAt({ cut: { frame: null } }, 120).shown, true);
});

test("the people check says which frames it could not vouch for", () => {
  assert.deepEqual(visionNotes({ checks: { frames: 121, people_max: 0, people_frames: 0, people_checked: 70, people_unvouched: 52, people_unvouched_from: 70 } }),
    ["Rain on people was checked on frames 0 to 69 only. From frame 70 the map may not lie on them: look at those frames."]);
  assert.deepEqual(visionNotes({ checks: { people_max: null, people_frames: 0, people_checked: 0, people_unvouched: 12, people_unvouched_from: 0 } }),
    ["Rain on people could not be checked on any frame: the map may not lie on them. Look at the whole take."]);
  assert.deepEqual(visionNotes({ checks: { people_max: 0, people_frames: 0, people_checked: 122, people_unvouched: 0, people_unvouched_from: null } }), []);
  assert.deepEqual(visionNotes({ checks: { people_max: 0, people_frames: 0 } }), []);
});

test("the card wires the cut into the buttons and the frame", async () => {
  const src = await import("node:fs").then((fs) => fs.readFileSync(new URL("../../web/ads/rain.js", import.meta.url), "utf8"));
  assert.match(src, /cardView\(card, job, problem, here, f, needsCameraWord\(camInfo\) && !accept\.checked\)/);   // the buttons
  assert.match(src, /go\.disabled = !v\.go;/);
  assert.match(src, /previewBtn\.disabled = !v\.preview;/);
  assert.match(src, /state\.textContent = v\.text;/);
  const ed = await import("node:fs").then((fs) => fs.readFileSync(new URL("../../web/ads/mapeditor.js", import.meta.url), "utf8"));   // the map editor, out of rain.js
  assert.match(ed, /if \(!v\.map\) return;/);                                        // the map past the cut
  assert.match(ed, /const setFrame = [^\n]*paint\(\); paintGo\(\); \};/);          // a new frame repaints the buttons too
  assert.match(ed, /h\("div", \{ cls: "scrub" \}, scrub, count\), cutNote,/);     // the note is laid out under the scrubber
  assert.match(src, /if \(g\.cut\) card\.cut = g\.cut;/);                          // the look at the gate brings the cut
});

// ---- the review of 2026-11-25: what the card shows, as data
const ready = { blocked: "", cut: { checked: true, frame: null, words: "" } };
test("the card's buttons and state on a take with a cut", () => {
  let v = cardView(cutCard, null, "", true, 30);
  assert.equal(v.state, "cut"); assert.equal(v.text, CUT_WORDS); assert.equal(v.warn, true);
  assert.equal(v.go, false); assert.equal(v.preview, true); assert.equal(v.map, true); assert.equal(v.cutNote, "");
  v = cardView(cutCard, null, "", true, 80);
  assert.equal(v.go, false); assert.equal(v.preview, false); assert.equal(v.map, false);
  assert.equal(v.cutNote, "Another shot from frame 70: the map is not carried past it. Frame 80 is at or after the cut at frame 70: it is another shot, and the map was drawn on the first. Preview a frame before 70.");
  v = cardView(ready, null, "", true, 80);
  assert.equal(v.state, "ready"); assert.equal(v.go, true); assert.equal(v.preview, true); assert.equal(v.map, true); assert.equal(v.warn, false);
  assert.equal(cardView(ready, null, "", true, 80, true).go, false);                   // the camera path still needs its tick
  assert.equal(cardView(ready, null, "Draw the map first.", true, 0).text, "Draw the map first.");
  v = cardView({ ...cutCard, blocked: "ComfyUI is rendering." }, null, "", true, 30);
  assert.equal(v.preview, false); assert.equal(v.lookAgain, true);                     // a render holds the preview too, and the gate is looked at again
});

test("a card read while ComfyUI rendered starts nothing until the cut is known", () => {
  const open = { blocked: "ComfyUI is rendering.", cut: { checked: false, frame: null, words: "" } };
  let v = cardView(open, null, "", true, 10);
  assert.equal(v.state, "blocked"); assert.equal(v.go, false); assert.equal(v.preview, false); assert.equal(v.lookAgain, true);
  v = cardView({ ...open, blocked: "" }, null, "", true, 10);                           // the render ended but the take was not read
  assert.equal(v.state, "unchecked"); assert.equal(v.text, CUT_UNCHECKED_WORDS); assert.equal(v.warn, true);
  assert.equal(v.go, false); assert.equal(v.preview, false); assert.equal(v.map, true);
  assert.equal(STATE_WORDS.unchecked, CUT_UNCHECKED_WORDS);
  v = cardView({ ...open, blocked: "", cut: cutCard.cut }, null, "", true, 75);        // the gate brought the cut
  assert.equal(v.state, "cut"); assert.equal(v.map, false);
});

test("a cut at frame 1 leaves only frame 0", () => {
  assert.equal(previewAllowed({ cut: { checked: true, frame: 1, kind: "cut" } }, 4).words.endsWith("Only frame 0 lies before it."), true);
});

test("the people line says which frames, when they do not run to the end", () => {
  assert.deepEqual(visionNotes({ checks: { frames: 99, people_max: 0, people_frames: 0, people_checked: 70, people_unvouched: 30, people_unvouched_from: 70 } }),
    ["Rain on people was checked on frames 0 to 69 only. From frame 70 the map may not lie on them: look at those frames."]);
  assert.deepEqual(visionNotes({ checks: { frames: 99, people_max: 0, people_frames: 0, people_checked: 90, people_unvouched: 10, people_unvouched_from: 40 } }),
    ["Rain on people could not be checked on 10 frames, the first at frame 40: the map may not lie on them there. Look at those frames."]);
});
