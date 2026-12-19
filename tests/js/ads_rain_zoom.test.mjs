// Add rain: zoom and pan on the picture the map is drawn on. The view is the part of the picture on screen, in the take's own pixels.
import test from "node:test";
import assert from "node:assert/strict";
import { ZOOM_MAX, ZOOM_STEPS, fitView, clampView, zoomAt, zoomStep, wheelZoom, panBy, viewBoxOf, toMap, zoomWords, sameView, onScreen, newShape, addPoint, movePoint } from "../../web/ads/rain_logic.js";

const map = { v: 1, width: 768, height: 1344, shapes: [] };
const rect = { left: 40, top: 100, width: 300, height: 525 };
const near = (a, b, d = 1e-6) => assert.ok(Math.abs(a - b) <= d, `${a} is not ${b}`);

test("the whole picture is shown to begin with", () => {
  assert.deepEqual(fitView(), { z: 1, x: 0, y: 0 });
  assert.equal(viewBoxOf(map, fitView()), "0 0 768 1344");
  assert.equal(zoomWords(fitView()), "100%");
});

test("a press lands on the picture exactly where it was made, at any zoom", () => {
  assert.deepEqual(toMap(map, fitView(), rect, 40, 100), [0, 0]);
  assert.deepEqual(toMap(map, fitView(), rect, 340, 625), [768, 1344]);
  const v = { z: 4, x: 200, y: 700 };   // 192 x 336 of the take's pixels fill the picture
  assert.deepEqual(toMap(map, v, rect, 40, 100), [200, 700]);
  const [x, y] = toMap(map, v, rect, 190, 362.5);
  near(x, 296); near(y, 868);
});

test("zooming keeps what is under the pointer under the pointer", () => {
  for (const z of ZOOM_STEPS) {
    const at = [300.5, 820.25], v0 = clampView(map, { z: 1.5, x: 120, y: 500 }), v1 = zoomAt(map, v0, z, at);
    if (z < 1.5) continue;   // zooming out may meet the picture's edge, which wins
    const sx = (v) => (at[0] - v.x) * v.z, sy = (v) => (at[1] - v.y) * v.z;
    near(sx(v1), sx(v0), 1e-6); near(sy(v1), sy(v0), 1e-6);
  }
});

test("the view never leaves the picture, and never goes past the limits", () => {
  assert.deepEqual(clampView(map, { z: 0.2, x: 50, y: 50 }), { z: 1, x: 0, y: 0 });
  assert.deepEqual(clampView(map, { z: 99, x: -10, y: 9999 }), { z: ZOOM_MAX, x: 0, y: 1344 - 1344 / ZOOM_MAX });
  assert.deepEqual(panBy(map, { z: 2, x: 0, y: 0 }, -50, 20), { z: 2, x: 0, y: 20 });
  assert.deepEqual(panBy(map, { z: 1, x: 0, y: 0 }, 50, 20), { z: 1, x: 0, y: 0 });
  for (const bad of [null, undefined, {}, { z: NaN, x: NaN, y: NaN }]) assert.deepEqual(clampView(map, bad), fitView());
});

test("zooming all the way out shows the whole picture again", () => {
  let v = { z: 8, x: 600, y: 1100 };
  for (let i = 0; i < 20; i++) v = zoomAt(map, v, zoomStep(v.z, -1), [700, 1200]);
  assert.deepEqual(v, fitView());
});

test("the buttons go through set steps and stop at the ends", () => {
  assert.equal(ZOOM_STEPS[0], 1);
  assert.equal(ZOOM_STEPS[ZOOM_STEPS.length - 1], ZOOM_MAX);
  assert.equal(zoomStep(1, 1), ZOOM_STEPS[1]);
  assert.equal(zoomStep(1, -1), 1);
  assert.equal(zoomStep(ZOOM_MAX, 1), ZOOM_MAX);
  assert.equal(zoomStep(2.7, 1), 3);   // from between two steps (a wheel left it there) to the next one
  assert.equal(zoomStep(2.7, -1), 2);
});

test("a wheel notch and a trackpad's small moves both zoom, the same way round, and never jump", () => {
  assert.ok(wheelZoom(2, -100, 0) > 2);
  assert.ok(wheelZoom(2, 100, 0) < 2);
  assert.ok(wheelZoom(2, -3, 0) > 2 && wheelZoom(2, -3, 0) < wheelZoom(2, -100, 0));
  assert.ok(wheelZoom(2, -3, 1) > wheelZoom(2, -3, 0));   // Firefox counts lines, not pixels
  assert.ok(wheelZoom(2, -100000, 0) <= 2 * 1.6);
  assert.equal(wheelZoom(1, 100, 0), 1);
  assert.equal(wheelZoom(ZOOM_MAX, -100, 0), ZOOM_MAX);
  assert.equal(wheelZoom(2, 0, 0), 2);
  assert.equal(wheelZoom(2, NaN, 0), 2);
});

test("when nothing would change, the page knows, so the wheel can scroll it as usual", () => {
  assert.ok(sameView(fitView(), zoomAt(map, fitView(), wheelZoom(1, 100, 0), [10, 10])));
  assert.ok(!sameView(fitView(), zoomAt(map, fitView(), wheelZoom(1, -100, 0), [10, 10])));
});

test("labels and handles keep their size on screen when zoomed in", () => {
  const one = onScreen(768, 300), four = onScreen(768, 300, 4);
  for (const k of ["font", "stroke", "handle", "gap"]) near(four[k] * 4, one[k]);
  near(one.font * 300 / 768, 13);
});

test("points placed while zoomed in can be a tenth of a pixel apart, and stay on the picture", () => {
  const m = { ...map, shapes: [] }, s = newShape(m, "front"), v = { z: 8, x: 300, y: 800 };
  addPoint(m, s, ...toMap(m, v, rect, 100, 200));
  addPoint(m, s, ...toMap(m, v, rect, 101, 200));
  assert.notDeepEqual(s.points[0], s.points[1]);
  movePoint(m, s, 0, ...toMap(m, v, rect, -5000, -5000));   // dragged far outside the picture
  assert.deepEqual(s.points[0], [0, 0]);
});

test("the zoom is said in words a person reads", () => {
  assert.equal(zoomWords({ z: 1.5, x: 0, y: 0 }), "150%");
  assert.equal(zoomWords({ z: 2.6789, x: 0, y: 0 }), "268%");
});

// ---------------------------------------------------------------- Phase D: what the review found (RULES.md, sections 6, 7 and 10)
import { CLICK_PX, DRAG_PX, EDGE_PX, pressStart, pressMove, pressEnd, DOUBLE_MS, wheelDoes, WHEEL_PAUSE, viewKey, keyDoes, zoomBy, zoomButtons, canPlace, loadingWords, frameWanted, frameKey,
  takesPicture, retryFrames, sharpWords, insertPoint, edgeReach, viewOn, labelAt, MAX_POINTS } from "../../web/ads/rain_logic.js";
import { seenPx } from "../../web/ads/selfcheck.js";

const SIZES = [[768, 1344], [544, 960], [1344, 768], [1000, 1000]];
const boxOf = (W, H, w = 296) => ({ left: 37.5, top: 81.25, width: w - 4, height: (w * H) / W - 4 });   // the picture's inside: the frame's shape less its 2 px border on each side
const toScreen = (m, v, r, p) => [r.left + ((p[0] - v.x) / (m.width / v.z)) * r.width, r.top + ((p[1] - v.y) / (m.height / v.z)) * r.height];   // how a stretched SVG draws a point (preserveAspectRatio "none")

test("a point drawn on screen and pressed there is the same point, in every shape of take and at every zoom, border and all", () => {
  for (const [width, height] of SIZES) {
    const m = { width, height }, r = boxOf(width, height);
    for (const z of [1, 2.37, ZOOM_MAX]) {
      for (const [x, y] of [[0, 0], [width, height], [width * 0.4, height * 0.7]]) {
        const v = clampView(m, { z, x, y }), w = width / v.z, hh = height / v.z;
        for (const p of [[v.x, v.y], [v.x + w, v.y], [v.x, v.y + hh], [v.x + w, v.y + hh], [v.x + w / 2, v.y + hh / 2]]) {
          const back = toMap(m, v, r, ...toScreen(m, v, r, p));
          near(back[0], p[0], 1e-6); near(back[1], p[1], 1e-6);
        }
      }
    }
  }
});

test("hundreds of steps in and out stay inside the limits and come back to exactly Fit", () => {
  for (const [width, height] of SIZES) {
    const m = { width, height };
    let v = fitView(), seed = 7;
    const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
    for (let i = 0; i < 600; i++) {
      const at = [rnd() * width, rnd() * height];
      v = i % 3 ? zoomAt(m, v, wheelZoom(v.z, (rnd() - 0.5) * 400, 0), at) : panBy(m, v, (rnd() - 0.5) * width, (rnd() - 0.5) * height);
      assert.ok(v.z >= 1 && v.z <= ZOOM_MAX && v.x >= 0 && v.y >= 0 && v.x + width / v.z <= width + 1e-6 && v.y + height / v.z <= height + 1e-6);
    }
    for (let i = 0; i < 40; i++) v = zoomAt(m, v, wheelZoom(v.z, 120, 0), [width * 0.9, height * 0.9]);
    assert.deepEqual(v, fitView());
    assert.equal(viewBoxOf(m, v), `0 0 ${width} ${height}`);
  }
});

test("the buttons zoom about the middle, and each is off when it would change nothing", () => {
  let v = zoomBy(map, fitView(), 1);
  assert.deepEqual(v, { z: 1.5, x: 128, y: 224 });
  assert.deepEqual(zoomBy(map, v, -1), fitView());
  assert.deepEqual(zoomButtons(fitView()), { in: true, out: false, fit: false });
  assert.deepEqual(zoomButtons(v), { in: true, out: true, fit: true });
  for (let i = 0; i < 12; i++) v = zoomBy(map, v, 1);
  assert.deepEqual(zoomButtons(v), { in: false, out: true, fit: true });
});

test("labels are 13 px and handles 7 px on screen at every zoom, as the interface check sees them", () => {
  for (const [width] of SIZES) for (const z of [1, 2, 4, 8]) {
    const shown = 292, s = onScreen(width, shown, z), scale = shown / (width / z);
    assert.equal(seenPx(s.font, scale), 13);
    near(s.handle * scale, 7);
  }
});

// ---- presses
const ev = (x, y, more = {}) => ({ id: 1, button: 0, buttons: 1, primary: true, x, y, t: 1000, ...more });
const box = { left: 0, top: 0, width: 384, height: 672 };   // half the take's size: one screen px is 2 of the take's at Fit
const tri = () => ({ id: "s1", kind: "front", label: "Mira", points: [[100, 100], [200, 100], [200, 300]] });
const IN = { z: 4, x: 96, y: 200 };

test("only a left or a middle press of the first pointer does anything", () => {
  assert.equal(pressStart(ev(5, 5, { button: 2, buttons: 2 }), { view: IN }), null);
  assert.equal(pressStart(ev(5, 5, { primary: false }), { view: IN }), null);
  assert.equal(pressStart(ev(5, 5), { view: IN, busy: true }), null);
  assert.equal(pressStart(ev(5, 5, { button: 3, buttons: 8 }), { view: IN }), null);
  assert.equal(pressStart(ev(5, 5, { button: 1, buttons: 4 }), { view: IN, point: 0 }).kind, "pan");
  assert.equal(pressStart(ev(5, 5), { view: IN, point: 0, from: [1, 1], at: [1, 1] }).kind, "handle");
  assert.equal(pressStart(ev(5, 5), { view: IN }).kind, "click");
});

test("another pointer's moves are not this press's", () => {
  const p = pressStart(ev(50, 50), { view: IN });
  assert.deepEqual(pressMove(p, ev(90, 90, { id: 2 }), map, box), { press: p, do: "none" });
  assert.equal(pressMove(null, ev(90, 90), map, box).do, "none");
});

test("a small movement is still a click, at the place that was pressed; more of it pans when zoomed in", () => {
  const s = tri(), at = toMap(map, IN, box, 100, 100);
  const p = pressStart(ev(100, 100), { view: IN, at });
  let r = pressMove(p, ev(102, 103), map, box);   // 3.6 px
  assert.equal(r.do, "none");
  assert.deepEqual(pressEnd(r.press, { selected: s, drawing: "s1", f: 0 }), { do: "add", at, last: null });
  r = pressMove(p, ev(100 + CLICK_PX, 100), map, box);
  assert.equal(r.do, "pan");
  r = pressMove(r.press, ev(100, 100), map, box);   // back where it began: the view too, and still no point
  assert.deepEqual(r.view, IN);
  assert.equal(pressEnd(r.press, { selected: s, drawing: "s1", f: 0 }).do, "quiet");
  assert.equal(s.points.length, 3);
});

test("at 1x a left drag stays a click, at the place that was pressed", () => {
  const p = pressStart(ev(100, 100), { view: fitView(), at: [200, 200] });
  const r = pressMove(p, ev(300, 260), map, box);
  assert.equal(r.do, "none");
  assert.deepEqual(pressEnd(r.press, { selected: tri(), drawing: "s1", f: 0 }), { do: "add", at: [200, 200], last: null });
});

test("a pan is worked out from where it began, so a long one never drifts", () => {
  let p = pressStart(ev(200, 200, { button: 1, buttons: 4 }), { view: IN }), r;
  for (let i = 0; i <= 500; i++) { r = pressMove(p, ev(200 + Math.sin(i) * 150, 200 + Math.cos(i * 1.7) * 150, { buttons: 4 }), map, box); p = r.press; }
  r = pressMove(p, ev(180, 210, { buttons: 4 }), map, box);
  near(r.view.x, 96 + (20 * 2) / 4, 1e-9); near(r.view.y, 200 - (10 * 2) / 4, 1e-9);
  assert.equal(r.view.z, 4);
  assert.equal(pressEnd(r.press, {}).do, "quiet");
});

test("the middle button pans even from a handle, never edits, and forgets the first half of a double click", () => {
  const s = tri(), last = { id: "s1", i: 0, t: 900 };
  for (const view of [IN, fitView()]) {
    const p = pressStart(ev(50, 50, { button: 1, buttons: 4 }), { view, point: 0, from: [100, 100], at: [100, 100] });
    assert.deepEqual(pressEnd(p, { selected: s, drawing: "s1", last, f: 0 }), { do: "quiet", last: null });
    assert.equal(pressMove(p, ev(80, 80, { buttons: 4 }), map, box).do, "pan");
  }
});

test("a handle moves only after 3 screen px, keeps where it was grabbed, and follows exactly from then on", () => {
  for (const z of [1, 4, 8]) {
    const v = clampView(map, { z, x: 90, y: 90 }), from = [110, 110], [hx, hy] = toScreen(map, v, box, from);
    const x = hx + 5, y = hy - 4;   // grabbed 6.4 px off its middle
    const p = pressStart(ev(x, y), { view: v, point: 0, from, at: toMap(map, v, box, x, y) });
    assert.equal(pressMove(p, ev(x + 2, y + 2), map, box).do, "none");   // 2.8 px
    let r = pressMove(p, ev(x + DRAG_PX, y), map, box);
    assert.equal(r.do, "drag");
    near(r.at[0], 110 + (DRAG_PX * 2) / z, 1e-6); near(r.at[1], 110, 1e-6);
    r = pressMove(r.press, ev(x + 1, y), map, box);   // once it moves, one px of the mouse is one px of the point
    assert.equal(r.do, "drag");
    near(r.at[0], 110 + 2 / z, 1e-6);
    assert.deepEqual(pressEnd(r.press, { selected: tri(), last: { id: "s1", i: 0, t: 999 }, f: 0 }), { do: "moved", i: 0, to: from, last: null });   // and it is no half of a double click
  }
});

test("a dragged point stays in the part of the picture on screen", () => {
  const p = pressStart(ev(100, 100), { view: IN, point: 1, from: [150, 250], at: [150, 250] });
  assert.deepEqual(pressMove(p, ev(9000, -9000), map, box).at, [96 + 768 / 4, 200]);
});

test("two quick presses on a still handle take the point out, once; with a pan, a drag or a wait in between they do not", () => {
  const s = tri(), hold = (t, last) => pressEnd(pressStart(ev(50, 50, { t }), { view: IN, point: 2, from: [1, 1], at: [1, 1] }), { selected: s, last, f: 0 });
  const one = hold(1000, null);
  assert.deepEqual(one, { do: "quiet", last: { id: "s1", i: 2, t: 1000 } });
  assert.deepEqual(hold(1000 + DOUBLE_MS - 1, one.last), { do: "remove", i: 2, at: [1, 1], last: null });
  assert.equal(hold(1000 + DOUBLE_MS + 1, one.last).do, "quiet");
  assert.equal(hold(1010, null).do, "quiet");   // what a pan, a drag or a click elsewhere leaves behind
});

test("a press that is cancelled changes nothing, and a dragged point goes back", () => {
  const s = tri(), from = [100, 100];
  const held = pressStart(ev(50, 50), { view: IN, point: 0, from, at: from });
  assert.deepEqual(pressEnd(held, { cancelled: true, selected: s, last: { id: "s1", i: 0, t: 999 }, f: 0 }), { do: "quiet", last: null });
  const moved = pressMove(held, ev(90, 90), map, box).press;
  assert.deepEqual(pressEnd(moved, { cancelled: true, selected: s, f: 0 }), { do: "restore", i: 0, to: from, last: null });
  assert.equal(pressEnd(pressStart(ev(5, 5), { view: IN, at: [1, 1] }), { cancelled: true, selected: s, drawing: "s1", f: 0 }).do, "quiet");
});

test("a move with no button down cancels the press (its release was never seen); one with only another button down ends it", () => {
  const p = pressStart(ev(50, 50), { view: IN, point: 0, from: [1, 1], at: [1, 1] });
  assert.equal(pressMove(p, ev(60, 60, { buttons: 0 }), map, box).do, "cancel");
  assert.equal(pressMove(p, ev(60, 60, { buttons: 2 }), map, box).do, "release");
  assert.equal(pressMove(p, ev(60, 60, { buttons: 3 }), map, box).do, "drag");   // a right press as well changes nothing
});

test("selecting and the help line wait for the release, and neither follows a pan", () => {
  const s = tri(), p = pressStart(ev(50, 50), { view: IN, other: "s2", at: [1, 1] });
  assert.deepEqual(pressEnd(p, { selected: s, f: 0 }), { do: "select", id: "s2", at: [1, 1], last: null });
  assert.equal(pressEnd(pressMove(p, ev(80, 50), map, box).press, { selected: s, f: 0 }).do, "quiet");
  assert.equal(pressEnd(pressStart(ev(50, 50), { view: IN, at: [1, 1] }), { selected: s, f: 0 }).do, "none");   // the help line
  assert.equal(pressEnd(pressStart(ev(50, 50), { view: IN, at: [1, 1] }), { selected: s, drawing: "s1", f: 9 }).do, "wrong_frame");
});

// ---- the frame on screen
test("points are placed, moved and taken out only on a frame whose picture is on screen", () => {
  assert.equal(canPlace(0, null), false);
  assert.equal(canPlace(60, { frame: 0, full: true }), false);
  assert.ok(canPlace(60, { frame: 60, full: false }) && canPlace(60, { frame: 60, full: true }));
  assert.equal(loadingWords(60), "Frame 60 is still loading. Place points when it shows.");
  const s = tri(), at = [1, 1], late = { view: IN, at, ready: false };
  assert.equal(pressEnd(pressStart(ev(50, 50), late), { selected: s, drawing: "s1", f: 0 }).do, "loading");
  const p = pressStart(ev(50, 50), { ...late, point: 0, from: at });
  assert.equal(pressMove(p, ev(150, 150), map, box).do, "none");
  assert.deepEqual(pressEnd(p, { selected: s, last: { id: "s1", i: 0, t: 999 }, f: 0 }), { do: "loading", last: null });
  assert.equal(pressEnd(pressStart(ev(50, 50), { ...late, other: "s2" }), { selected: s, f: 0 }).do, "select");   // choosing a shape is never held back
});

const wide = { width: 768, strip_w: 480, can: ["cutout", "body", "full"] };
const want = (o) => frameWanted({ f: 60, showing: null, card: wide, shownWidth: 296, zoom: 1, dpr: 1, ...o });
test("the small frame comes first, then the sharp one only when the small one would look soft", () => {
  assert.deepEqual(want(), { frame: 60, full: false });
  assert.deepEqual(want({ zoom: 8, showing: { frame: 0, full: true } }), { frame: 60, full: false });   // the small one first, however far in
  const small = { frame: 60, full: false };
  assert.equal(want({ showing: small, zoom: 1.62 }), null);              // 479.5 px of a 480 px strip
  assert.deepEqual(want({ showing: small, zoom: 1.63 }), { frame: 60, full: true });   // the frame already shown, only zoomed in
  assert.deepEqual(want({ showing: small, zoom: 1.1, dpr: 1.5 }), { frame: 60, full: true });
  assert.equal(want({ showing: { frame: 60, full: true }, zoom: 8 }), null);
  assert.equal(want({ f: 0, showing: { frame: 0, full: true }, zoom: 8 }), null);   // frame 0 is full size already
  assert.equal(want({ showing: small, zoom: 8, card: { ...wide, width: 480 } }), null);   // the strip holds all a 480 wide take has
  for (const old of [{ width: 768 }, { width: 768, strip_w: 480 }]) assert.equal(want({ showing: small, zoom: 8, card: old }), null);      // a server from before this: there is no such picture
});

test("a frame on its way is not asked for again, and a refused one waits for a new choice or the gate", () => {
  const small = { frame: 60, full: false };
  assert.equal(want({ pending: [{ frame: 60, full: false }] }), null);
  assert.equal(want({ pending: [{ frame: 12, full: false }] }), null);   // one small frame at a time
  assert.deepEqual(want({ pending: [{ frame: 12, full: true }] }), { frame: 60, full: false });   // a slow sharp one never holds the small one back
  assert.equal(want({ showing: small, zoom: 8, pending: [{ frame: 12, full: true }] }), null);    // one sharp read at a time
  for (const zoom of [2, 3, 8]) assert.equal(want({ showing: small, zoom, refused: [frameKey(60, true)] }), null);
  assert.equal(want({ refused: [frameKey(60, false)] }), null);
  assert.notEqual(frameKey(60, true), frameKey(60, false));
  assert.equal(retryFrames("ComfyUI is rendering.", ""), true);
  assert.equal(retryFrames("ComfyUI is rendering.", "ComfyUI is rendering."), false);
  assert.equal(retryFrames("", "ComfyUI is rendering."), false);   // the render that refused it has only now been seen
});

test("a picture that comes late, or is no better, is left out", () => {
  assert.equal(takesPicture({ frame: 60, full: false }, 61, { frame: 0, full: true }), false);
  assert.equal(takesPicture({ frame: 60, full: true }, 61, { frame: 61, full: false }), false);
  assert.equal(takesPicture({ frame: 60, full: false }, 60, { frame: 60, full: true }), false);
  assert.equal(takesPicture({ frame: 60, full: true }, 60, { frame: 60, full: false }), true);
  assert.equal(takesPicture({ frame: 60, full: false }, 60, null), true);
  assert.equal(sharpWords(60, "ComfyUI is rendering."), "Frame 60 is shown small for now. ComfyUI is rendering.");
});

// ---- the wheel and the keys
const wheel = (deltaY, timeStamp, more = {}) => ({ deltaY, deltaMode: 0, ctrlKey: false, cancelable: true, timeStamp, ...more });
test("a plain wheel zooms only on a picture in focus; otherwise the card scrolls, to the end of the spin", () => {
  let r = wheelDoes(null, wheel(-100, 0), false, fitView());
  assert.deepEqual([r.z, r.prevent, r.gesture.does], [null, false, "scroll"]);
  r = wheelDoes(r.gesture, wheel(-100, 200), true, fitView());   // the picture took the focus in the middle of it
  assert.equal(r.prevent, false);
  r = wheelDoes(r.gesture, wheel(-100, 200 + WHEEL_PAUSE + 1), true, fitView());
  assert.ok(r.z > 1 && r.prevent);
  assert.equal(wheelDoes(null, wheel(100, 0), true, fitView()).prevent, false);   // nothing to zoom out of: the card scrolls
});

test("a spin that reaches a limit goes on being a zoom, and never scrolls the card", () => {
  for (const [dy, z] of [[100, 1.2], [-100, 7.5]]) {
    let v = { z, x: 0, y: 0 }, g = null, t = 0;
    for (let i = 0; i < 12; i++) {
      const r = wheelDoes(g, wheel(dy, (t += WHEEL_PAUSE)), true, v);   // a pause of exactly 300 ms is the same spin
      assert.equal(r.prevent, true);
      g = r.gesture; v = zoomAt(map, v, r.z, [10, 10]);
    }
    assert.equal(v.z, dy > 0 ? 1 : ZOOM_MAX);
    assert.equal(wheelDoes(g, wheel(dy, t + WHEEL_PAUSE + 1), true, v).prevent, false);   // a new spin at the limit scrolls
  }
});

test("a pinch, or Ctrl and the wheel, always zooms the picture and never the page, with the focus or without", () => {
  for (const v of [fitView(), { z: ZOOM_MAX, x: 0, y: 0 }]) for (const dy of [-5, 5]) for (const focused of [true, false]) assert.equal(wheelDoes(null, wheel(dy, 0, { ctrlKey: true }), focused, v).prevent, true);
  const r = wheelDoes({ does: "scroll", t: 0 }, wheel(-5, 10, { ctrlKey: true }), false, fitView());
  assert.ok(r.prevent && r.z > 1);
  assert.equal(wheelDoes(r.gesture, wheel(-5, 20), false, { z: 2, x: 0, y: 0 }).prevent, true);   // Ctrl let go in the middle of it
});

test("a sideways swipe does nothing, every wheel counts in its own unit, and an event that cannot be stopped is left alone", () => {
  assert.deepEqual(wheelDoes(null, wheel(0, 0, { deltaX: 90 }), true, fitView()), { gesture: null, z: null, prevent: false });
  assert.deepEqual(wheelDoes({ does: "zoom", t: 0 }, wheel(0, 250), true, fitView()), { gesture: { does: "zoom", t: 250 }, z: null, prevent: false });
  let r = wheelDoes(null, wheel(-100, 0, { cancelable: false }), true, fitView());
  assert.deepEqual([r.z, r.prevent], [null, false]);
  assert.equal(wheelDoes(r.gesture, wheel(-100, 10), true, fitView()).prevent, false);   // that spin is already scrolling the card
  assert.equal(wheelDoes(null, wheel(-5, 0, { cancelable: false, ctrlKey: true }), true, fitView()).prevent, false);
  const line = wheelDoes(null, wheel(-3, 0, { deltaMode: 1 }), true, fitView()).z, page = wheelDoes(null, wheel(-1, 0, { deltaMode: 2 }), true, fitView()).z;
  assert.ok(line > 1 && page > line && page <= 1.5);
  let v = fitView(), g = null;
  for (let i = 0; i < 20; i++) { r = wheelDoes(g, wheel(-2, i * 16), true, v); g = r.gesture; v = zoomAt(map, v, r.z, [10, 10]); }
  near(v.z, Math.exp(0.08), 1e-9);   // twenty small trackpad steps are one small zoom
});

test("a spin that began beside the picture stays a scroll over it, and one that began on it never scrolls the card beside it", () => {
  const off = wheelDoes(null, wheel(-100, 0, { over: false }), false, fitView());
  assert.equal(off.prevent, false);
  assert.equal(wheelDoes(off.gesture, wheel(-100, 100), true, fitView()).prevent, false);
  const r = wheelDoes({ does: "zoom", t: 0 }, wheel(-100, 100, { over: false }), true, { z: 2, x: 0, y: 0 });
  assert.deepEqual([r.z, r.prevent], [null, true]);
  assert.equal(wheelDoes(null, wheel(-5, 0, { over: false, ctrlKey: true }), false, fitView()).prevent, false);   // beside the picture nothing is taken
});

test("the picture's keys are its own: never with Ctrl, Alt or the Windows key, and never Escape", () => {
  for (const key of ["+", "="]) assert.deepEqual(viewKey({ key }), { do: "in" });
  for (const key of ["-", "_"]) assert.deepEqual(viewKey({ key }), { do: "out" });
  assert.deepEqual(viewKey({ key: "0" }), { do: "fit" });
  assert.deepEqual(viewKey({ key: "+", code: "NumpadAdd" }), { do: "in" });
  assert.deepEqual(viewKey({ key: "-", code: "NumpadSubtract" }), { do: "out" });
  assert.deepEqual(viewKey({ key: "Insert", code: "Numpad0" }), { do: "fit" });   // Num Lock off
  assert.deepEqual(viewKey({ key: "ArrowLeft" }), { do: "pan", dx: -1, dy: 0 });
  assert.deepEqual(viewKey({ key: "ArrowDown", code: "Numpad2" }), { do: "pan", dx: 0, dy: 1 });
  for (const key of ["+", "=", "-", "_", "0", "ArrowLeft"]) for (const mod of ["ctrlKey", "metaKey", "altKey"]) assert.equal(viewKey({ key, [mod]: true }), null);
  for (const key of ["Escape", " ", "Enter", "Tab", "1", "a", "constructor"]) assert.equal(viewKey({ key }), null);
});

test("an arrow pans while there is somewhere to go; held down, it stops at the edge and never goes on to scroll the card", () => {
  assert.equal(keyDoes(map, fitView(), { key: "ArrowDown" }).prevent, false);
  assert.equal(keyDoes(map, fitView(), { key: "ArrowDown", repeat: true }, null).prevent, false);   // it began as a scroll and stays one
  let v = { z: 2, x: 0, y: 500 }, held = null;
  for (let i = 0; i < 20; i++) { const r = keyDoes(map, v, { key: "ArrowDown", repeat: i > 0 }, held); assert.equal(r.prevent, true); v = r.view; held = r.held; }
  assert.deepEqual(v, { z: 2, x: 0, y: 672 });
  assert.equal(keyDoes(map, v, { key: "ArrowDown" }, held).prevent, false);   // pressed again, the card scrolls
  assert.equal(keyDoes(map, v, { key: "ArrowUp" }, held).prevent, true);
  for (const key of ["+", "-", "0"]) assert.equal(keyDoes(map, fitView(), { key }).prevent, true);   // also at a limit
  assert.deepEqual(keyDoes(map, v, { key: "0" }).view, fitView());
  assert.deepEqual(keyDoes(map, v, { key: "Escape" }), { view: v, prevent: false, held: null });
});

// ---- adding to an outline, and finding one
const area = (pts) => Math.abs(pts.reduce((a, [x, y], i) => { const [u, v] = pts[(i + 1) % pts.length]; return a + x * v - u * y; }, 0)) / 2;
test("a point added beside an edge of a finished outline goes into that edge", () => {
  const m = { width: 768, height: 1344, shapes: [] }, s = newShape(m, "front");
  s.points = [[300, 400], [500, 400], [500, 900], [300, 900]];
  assert.equal(area(s.points), 100000);
  const worse = { points: s.points.map((p) => [...p]) };
  addPoint(m, worse, 400, 396);
  assert.ok(area(worse.points) <= 76000);   // what appending did: the bottom left corner was cut off
  assert.ok(insertPoint(m, s, 400, 396, edgeReach(768, 296, 1)));
  assert.deepEqual(s.points[1], [400, 396]);
  assert.equal(area(s.points), 100400);
  insertPoint(m, s, 298, 650, 10);            // the last edge, back to the first point
  assert.deepEqual(s.points[s.points.length - 1], [298, 650]);
  assert.equal(s.points.length, 6);
});

test("every edge takes its own point at every zoom, and a press further away is added at the end", () => {
  for (const z of [1, 2, 4, 8]) {
    const reach = edgeReach(768, 296, z);
    near((reach * z * 296) / 768, EDGE_PX);
    const square = [[100, 100], [300, 100], [300, 300], [100, 300]];
    for (let i = 0; i < 4; i++) {
      const s = { points: square.map((p) => [...p]) }, a = square[i], b = square[(i + 1) % 4], mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      insertPoint(map, s, ...mid, reach);
      assert.deepEqual(s.points[i + 1], mid);
    }
    const s = { points: square.map((p) => [...p]) };
    insertPoint(map, s, 300 + reach + 1, 200, reach);
    assert.equal(s.points[4][1], 200);
  }
});

test("between two edges that are both near, the nearer one takes the point", () => {
  for (const [x, i] of [[101, 4], [104, 2]]) {   // a post 5 px wide: its right edge is the second, its left edge the last
    const post = { points: [[100, 100], [105, 100], [105, 500], [100, 500]] };
    insertPoint(map, post, x, 300, 10);
    assert.deepEqual(post.points[i], [x, 300]);
  }
});

test("a first drawing keeps the order of the clicks, and a shape still holds 64 points", () => {
  const s = { points: [[0, 0], [100, 0], [100, 100]] };
  insertPoint(map, s, 50, 1, 0);   // no reach: the outline is not finished yet
  assert.deepEqual(s.points[3], [50, 1]);
  const two = { points: [[0, 0], [100, 0]] };
  insertPoint(map, two, 50, 1, 10);
  assert.deepEqual(two.points[2], [50, 1]);
  const full = { points: Array.from({ length: MAX_POINTS }, (_, i) => [i, 0]) };
  assert.equal(insertPoint(map, full, 5, 0, 10), false);
  assert.equal(full.points.length, MAX_POINTS);
});

test("a shape chosen in the list comes into view, with no more zooming out than it needs", () => {
  const v = { z: 4, x: 0, y: 0 };   // 192 x 336 of the take's pixels
  assert.equal(viewOn(map, v, []), v);
  assert.equal(viewOn(map, v, [[700, 1300], [190, 330]]), v);   // one point in view is enough
  const small = viewOn(map, v, [[600, 1000], [700, 1000], [700, 1100]]);
  assert.equal(small.z, 4);
  near(small.x + 96, 650); near(small.y + 168, 1050);          // its middle in the middle
  const pts = [[300, 400], [700, 400], [700, 1200]], big = viewOn(map, v, pts);
  assert.ok(big.z < 4 && big.z > 1);
  for (const [x, y] of pts) assert.ok(x > big.x && x < big.x + 768 / big.z && y > big.y && y < big.y + 1344 / big.z);
  assert.ok(768 / big.z < 400 * 1.2 || 1344 / big.z < 800 * 1.2);   // and little more than it
  assert.deepEqual(viewOn(map, { z: 8, x: 300, y: 600 }, [[0, 0], [768, 0], [768, 1344]]), fitView());
  const off = viewOn(map, v, [[900, 1500], [950, 1500], [950, 1600]]);   // carried off the picture by the camera
  assert.ok(Number.isFinite(off.x) && off.z === 4);
});

test("a label sits at the first point in view, inside the view, and there is none when no point is", () => {
  for (const z of [1, 2, 8]) {
    const v = clampView(map, { z, x: 300, y: 600 }), w = 768 / z, hh = 1344 / z, size = onScreen(768, 296, z), width = size.font * 6;
    for (const p of [[v.x, v.y], [v.x + w, v.y + hh], [v.x + w, v.y], [v.x + w / 2, v.y + hh / 2]]) {
      const [x, y] = labelAt(map, v, [[v.x - 5, v.y], p], size, width);
      assert.ok(x >= v.x && x + width <= v.x + w + 1e-6 && y - size.font >= v.y - 1e-6 && y <= v.y + hh, `${z} ${p}`);
    }
  }
  const v = { z: 4, x: 300, y: 600 }, size = onScreen(768, 296, 4);
  assert.equal(labelAt(map, v, [[0, 0], [10, 10]], size, 5), null);
  assert.equal(labelAt(map, v, [], size, 5), null);
  const long = labelAt(map, v, [[310, 700]], size, 4000);   // a name wider than the picture starts at its left edge
  assert.ok(long[0] >= v.x && long[0] < v.x + 20);
});
