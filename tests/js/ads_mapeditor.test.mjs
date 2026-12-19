// Weather and light, Phase 0 (plan 26.12): the map editor taken out of the Add rain card into web/ads/mapeditor.js with no change in what
// it does, compare() moved into ui.js, and a take drawn on a copy that has only provenance.post read by its own words. The Add rain
// card's own tests (ads_rain*.test.mjs) still draw the real card through rain.js; these draw the editor on its own.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { install, texts, button, settle } from "./ads_dom.mjs";
import { KINDS } from "../../web/ads/rain_logic.js";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------- where the code lives
test("the map editor is its own module, and the rain card draws with it", () => {
  const ed = read("../../web/ads/mapeditor.js"), rain = read("../../web/ads/rain.js"), lib = read("../../web/ads/library.js"), ui = read("../../web/ads/ui.js");
  for (const name of ["mapEditor", "picture", "fetchPicture", "free", "zoomRow"]) assert.match(ed, new RegExp(`^export (?:function|const) ${name}\\b`, "m"), name);
  assert.match(rain, /^import \{[^}]*\bmapEditor\b[^}]*\} from "\.\/mapeditor\.js";$/m);
  for (const gone of [/const setFrame = /, /const drawList = /, /const pressed = /, /const loadFrame = /, /left\.addEventListener\("wheel"/, /const picture = /]) assert.doesNotMatch(rain, gone, String(gone));
  // nothing new is sent from the editor: it has no address of its own and posts nothing
  assert.doesNotMatch(ed, /\/ads\/api\//);
  assert.doesNotMatch(ed, /\bpost\(|method: "POST"/);
  // compare() is one function, in ui.js, used by the Library
  assert.match(ui, /^export function compare\(beforeUrl, afterUrl, alt\) \{$/m);
  assert.doesNotMatch(lib, /function compare\(/);
  assert.match(lib, /^import \{[^}]*\bcompare\b[^}]*\} from "\.\/ui\.js";$/m);
  assert.match(lib, /compare\(media\(cur\.parent\.file, 960\), media\(cur\.file, 960\), name\)/);
});

// ---------------------------------------------------------------- the editor on its own, on the stand-in page
const BOX = { left: 10, top: 20, width: 292, height: 518 };
const CARD = { width: 768, height: 1344, frames: 121, strip_w: 480, can: ["cutout", "body", "full"], cut: { checked: true, frame: null, words: "" }, blocked: "" };
const MAP = { v: 1, width: 768, height: 1344, shapes: [{ id: "s1", kind: "front", label: "Mira", points: [[300, 400], [500, 400], [500, 900], [300, 900]] }] };

async function editor({ card = CARD, map = MAP, kinds = KINDS, also = false } = {}) {
  const page = install(async () => ({ ok: true })), doc = page.document, made = { blobs: [], freed: [] };
  const base = globalThis.fetch;
  globalThis.fetch = async (url, opts) => { const r = await base(url, opts); return { ...r, blob: async () => ({ from: String(url) }) }; };
  globalThis.Image = class { decode() { return Promise.resolve(); } };
  URL.createObjectURL = (b) => { const u = `blob:${made.blobs.length}:${b.from}`; made.blobs.push(u); return u; };
  URL.revokeObjectURL = (u) => made.freed.push(u);
  const { mapEditor, picture } = await import("../../web/ads/mapeditor.js");
  const st = { map: structuredClone(map), card: structuredClone(card), job: null, camera: null, takeN: 3 };
  const log = { changed: 0, painted: 0, refused: 0, said: [], urls: [] };
  let line = "";
  const other = also ? picture("frame is-preview", "Preview") : null;
  const ed = mapEditor({
    get map() { return st.map; }, get card() { return st.card; }, get job() { return st.job; }, get camera() { return st.camera; }, get takeN() { return st.takeN; },
    kinds, also: other ? [other] : [], gone: () => false,
    frameUrl: (w) => { log.urls.push(w); return `/frame?at=${w.frame}${w.full ? "&full=1" : ""}`; },
    say: (t) => { line = t || ""; log.said.push(line); }, said: () => line,
    paintGo: () => { log.painted += 1; }, onChange: () => { log.changed += 1; }, onRefused: async () => { log.refused += 1; } });
  ed.start();
  const host = doc.createElement("div"), right = doc.createElement("div");
  ed.layout(...(other ? [other.box] : []));
  right.append(...ed.adders(), ed.note, ed.list, ed.kindHelp);
  host.append(ed.left, right);
  doc.body.append(host);
  ed.drawList();
  ed.setView({ z: 1, x: 0, y: 0 });
  for (const p of [ed.pic, ...(other ? [other] : [])]) { const o = p.over; o.clientWidth = BOX.width; o.getBoundingClientRect = () => ({ ...BOX }); }
  ed.loadFrame();
  await settle(20);
  const fire = (el, type, props = {}) => { const e = Object.assign(new page.Ev(type, { bubbles: true, cancelable: true }), props); el.dispatchEvent(e); return e; };
  const at = (px, py) => { const [x, y, w, hh] = ed.pic.over.getAttribute("viewBox").split(" ").map(Number); return { clientX: BOX.left + ((px - x) / w) * BOX.width, clientY: BOX.top + ((py - y) / hh) * BOX.height }; };
  let t = 10000;
  const click = (px, py) => { const a = { pointerId: 1, isPrimary: true, button: 0, buttons: 1, timeStamp: (t += 1000), ...at(px, py) }; fire(ed.pic.over, "pointerdown", a); fire(ed.pic.over, "pointerup", { ...a, buttons: 0 }); };
  return { ed, st, log, page, doc, host, other, made, fire, click, line: () => line };
}

test("the editor lays out the left column as the card did, and asks for frame 0 through the address it is given", async () => {
  const c = await editor({ also: true });
  assert.deepEqual(c.ed.left.children.map((x) => x.className), ["zoom", "t-meta", "frame", "scrub", "t-meta", "t-meta", "frame is-preview"]);
  assert.deepEqual(c.log.urls, [{ frame: 0, full: false }]);   // frame 0 is always full size: the small one is the sharp one
  assert.match(c.ed.pic.image.getAttribute("href"), /^blob:0:\/frame\?at=0$/);
  assert.equal(c.ed.pic.box.getAttribute("aria-label"), "Frame 0 of take 3, with the map");
  for (const p of [c.ed.pic, c.other]) {
    assert.equal(p.box.style.aspectRatio, "768 / 1344");
    assert.deepEqual([p.image.getAttribute("width"), p.image.getAttribute("height")], ["768", "1344"]);
  }
  assert.equal(c.other.over.getAttribute("viewBox"), c.ed.pic.over.getAttribute("viewBox"));   // the other picture looks at the same place
  assert.deepEqual(c.page.calls.filter((x) => x.method !== "GET"), []);
});

test("the kinds it is given are the kinds it offers, with their help", async () => {
  const kinds = [{ id: "ground", word: "Ground", dash: "6 3 2 3", help: "Splashes land here." }, { id: "front", word: "In front", dash: "", help: "Nothing lands on it." }];
  const c = await editor({ kinds });
  const pick = c.host.querySelector('[aria-label="Kind of the new shape"]');
  assert.deepEqual(pick.querySelectorAll("option").map((o) => o.getAttribute("value")), ["ground", "front"]);
  assert.deepEqual(c.host.querySelector('[aria-label="Kind of Mira"]').querySelectorAll("option").map(texts), ["Ground", "In front"]);
  assert.deepEqual(c.ed.kindHelp.children.map(texts), ["Ground Splashes land here.", "In front Nothing lands on it."]);
});

test("every change to the map is told to its owner, and the buttons are painted again", async () => {
  const c = await editor();
  button(c.host, "Add a shape").click();
  assert.equal(c.st.map.shapes.length, 2);
  assert.equal(c.st.map.shapes[1].kind, "ground");
  assert.equal(c.ed.sel, c.st.map.shapes[1].id);
  const was = { ...c.log };
  c.click(100, 100);
  assert.deepEqual(c.st.map.shapes[1].points, [[100, 100]]);
  assert.equal(c.log.changed, was.changed + 1);
  assert.ok(c.log.painted > was.painted);
  // the camera tick on a shape is a change the owner hears of
  const cam = c.host.querySelector('[aria-label="Measure the camera on Mira"]');
  cam.checked = true; c.fire(cam, "change");
  assert.equal(c.st.map.shapes[0].anchor, true);
  assert.equal(c.log.changed, was.changed + 2);
});

test("the editor reads the live map: one put in its place by the owner is the one drawn and edited", async () => {
  const c = await editor();
  c.st.map = { ...structuredClone(MAP), shapes: [{ id: "p", kind: "water", label: "Pond", points: [[0, 1000], [768, 1000], [768, 1300], [0, 1300]] }] };
  c.ed.sel = "p"; c.ed.drawing = null;
  c.ed.changed();
  assert.deepEqual(c.ed.list.querySelectorAll(".row").map((r) => r.querySelector("input").getAttribute("value")), ["Pond"]);
  assert.equal(c.ed.pic.marks.querySelectorAll('[data-id="p"]').length, 1);
  assert.equal(c.ed.pic.marks.querySelectorAll("[data-i]").length, 4);   // the chosen shape's handles
});

test("the slider moves the frame; the owner reads which frame is on screen", async () => {
  const c = await editor();
  const s = c.ed.left.querySelector('[aria-label="Frame to look at"]');
  s.value = "60"; c.fire(s, "input");
  assert.equal(c.ed.frame, 60);
  assert.equal(texts(c.ed.left.querySelector(".scrub")), "Frame 60");
  await wait(250);
  assert.deepEqual(c.log.urls.map((w) => w.frame), [0, 60]);
  c.ed.setFrame(0);
  assert.equal(c.ed.frame, 0);
});

test("a refused frame waits for the owner's look at the gate, and says why it is not shown", async () => {
  const c = await editor();
  globalThis.fetch = async () => ({ ok: false, status: 409, json: async () => ({ ok: false, error: "ComfyUI is rendering." }) });
  c.ed.setFrame(40);
  await wait(250);
  assert.equal(c.log.refused, 1);
  assert.match(c.line(), /^Frame 40 could not be shown/);
  c.ed.tidy();
});

test("the editor gives back the frame's picture when it is tidied", async () => {
  const c = await editor();
  const shown = c.ed.pic.got.url;
  c.ed.tidy();
  assert.ok(c.made.freed.includes(shown));
  assert.equal(c.ed.pic.got, null);
});

// ---------------------------------------------------------------- compare(), now in ui.js
test("compare() is the Library's before and after: half and half, by keys in fives, never past either end", async () => {
  const page = install(async () => ({ ok: true }));
  const { compare } = await import("../../web/ads/ui.js");
  const box = compare("/before.png", "/after.png", "Mira, v3");
  page.document.body.append(box);
  const [before, after] = box.querySelectorAll("img"), handle = box.querySelector('[role="slider"]');
  assert.equal(box.className, "ads-compare");
  assert.deepEqual([before.getAttribute("src"), before.getAttribute("alt"), after.getAttribute("src"), after.getAttribute("alt"), after.className], ["/before.png", "The parent picture", "/after.png", "Mira, v3", "after"]);
  assert.deepEqual([box.style["--cut"], handle.getAttribute("aria-valuenow"), handle.getAttribute("aria-label")], ["50%", "50", "Before and after: drag, or use the arrow keys"]);
  const key = (k) => { const e = new page.Ev("keydown", { key: k, bubbles: true, cancelable: true }); handle.dispatchEvent(e); return e.defaultPrevented; };
  assert.equal(key("ArrowRight"), true);
  assert.equal(handle.getAttribute("aria-valuenow"), "55");
  for (let i = 0; i < 20; i++) key("ArrowRight");
  assert.equal(box.style["--cut"], "100%");
  for (let i = 0; i < 30; i++) key("ArrowLeft");
  assert.equal(box.style["--cut"], "0%");
  assert.equal(key("Enter"), false);
  assert.deepEqual(box.querySelectorAll(".tag").map(texts), ["Before", "After"]);
});

// ---------------------------------------------------------------- a take drawn on a copy: rain, or (later) weather and light
test("laidOn: a rain take reads as it always has, a take with only provenance.post reads as weather and light", async () => {
  install(async () => ({ ok: true }));
  const { laidOn } = await import("../../web/ads/ui.js");
  const RAIN_LINE = "Rain added to take 2. The film uses this take when it is kept; the next clip is always made from the clean take.";
  for (const t of [null, undefined, {}, { n: 1 }, { n: 1, provenance: {} }, { n: 1, provenance: { quality: "final" } }]) assert.equal(laidOn(t), null);
  assert.deepEqual(laidOn({ n: 4, provenance: { rain: { source: { n: 2 } } } }), { kind: "rain", tag: " rain", line: RAIN_LINE });
  // a take with both is read as a rain take, word for word as today, until the words for its light are written (Phase 1)
  assert.deepEqual(laidOn({ n: 4, provenance: { rain: { source: { n: 2 } }, post: { v: 1, source: { n: 2 } } } }), { kind: "rain", tag: " rain", line: RAIN_LINE });
  assert.deepEqual(laidOn({ n: 4, provenance: { post: { v: 1, source: { n: 2, sha256: "ab" } } } }),
    { kind: "post", tag: " light", line: "Weather and light added to take 2. The film uses this take when it is kept; the next clip is always made from the clean take." });
  assert.equal(laidOn({ n: 4, provenance: { post: {} } }).line, "Weather and light added to another take. The film uses this take when it is kept; the next clip is always made from the clean take.");
});

test("the take's chip and line read laidOn, and the cut-out lines stay with provenance.rain only", () => {
  const src = read("../../web/ads/shot.js");
  assert.match(src, /"t" \+ t\.n \+ \(laidOn\(t\)\?\.tag \|\| ""\)/);
  assert.match(src, /laidOn\(curTake\) \? h\("p", \{ cls: "t-meta", "data-part": laidOn\(curTake\)\.kind,/);
  assert.match(src, /curTake\.provenance\?\.rain \? h\("ul", \{ cls: "ads-list", "data-part": "rain-cutout"/);
  assert.match(src, /cutoutLines\(curTake\.provenance\.rain\.vision, curTake\.n\)/);
  assert.match(src, /btn\("Weather and light", \{ icon: "rain"/);   // the button Add rain became in Phase 1
});

test("compare() uses the slider maths of look_logic.js, Home and End included", async () => {
  const src = read("../../web/ads/ui.js");
  assert.match(src, /^import \{[^}]*\bcompareAt\b[^}]*\bcompareKey\b[^}]*\bcompareView\b[^}]*\} from "\.\/look_logic\.js";$/m);
  const page = install(async () => ({ ok: true }));
  const { compare } = await import("../../web/ads/ui.js");
  const box = compare("/before.png", "/after.png", "Mira, v3"), handle = box.querySelector('[role="slider"]');
  page.document.body.append(box);
  const key = (k) => { const e = new page.Ev("keydown", { key: k, bubbles: true, cancelable: true }); handle.dispatchEvent(e); return e.defaultPrevented; };
  assert.equal(key("Home"), true);
  assert.deepEqual([box.style["--cut"], handle.getAttribute("aria-valuenow")], ["0%", "0"]);
  assert.equal(key("End"), true);
  assert.deepEqual([box.style["--cut"], handle.getAttribute("aria-valuenow")], ["100%", "100"]);
});
