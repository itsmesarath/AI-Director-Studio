// Weather and light, Phase 1 (plan 26.12, 26.10 "Words on screen", 26.14): the card that Add rain became, drawn for real (web/ads/rain.js)
// on the stand-in page, the button on the shot, the tour stop, the run list's label and the take's words. Seeing a mode sends nothing;
// one press sends the word needWord gives, once. A server from before this one (no card.can_look) gets the rain card as it was, titled Add rain.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { install, texts, button, settle } from "./ads_dom.mjs";
import { registryCard } from "../../web/ads/look_logic.js";
import { runLabel, arrivalOf } from "../../web/ads/runs_logic.js";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------- the button, the tour and the words that stay
test("the shot's button is Weather and light, with the rain icon and the plan's title", () => {
  const src = read("../../web/ads/shot.js");
  assert.match(src, /btn\("Weather and light", \{ icon: "rain", title: "Change the time of day, light lamps, add haze or rain, on a copy of this take\. It lands as a new draft take; this take is not changed\.", onclick: \(\) => openRain\(ctx, sh, curTake\.n\) \}\)/);
  assert.doesNotMatch(src, /btn\("Add rain"/);
});

test("the tour presses Weather and light, and visits each mode the card shows", () => {
  const src = read("../../web/ads/selfcheck.js");
  assert.match(src, /press\(\/\^Weather and light\$\/\)/);
  assert.doesNotMatch(src, /press\(\/\^Add rain\$\/\)/);
  assert.match(src, /\.ads-rain \.modes button:not\(\[disabled\]\)/);
});

test("the words the old tests hang on stay: the style sheet's comment, the draft key and the rain button's words", () => {
  const css = read("../../web/ads/ads.css"), rain = read("../../web/ads/rain.js");
  assert.ok(css.indexOf("/* Add rain:") >= 0 && css.indexOf("/* Add rain:") < css.indexOf(".ads-rain .scrub"));
  assert.doesNotMatch(css.slice(css.indexOf("/* Add rain:"), css.indexOf(".ads-rain .scrub")), /transition|transform|overflow: auto/);
  assert.match(rain, /draftKey\(S\.name, sh\.id, takeN\)/);
  assert.match(rain, /^import \{[^}]*\bneedWord\b[^}]*\} from "\.\/look_logic\.js";$/m);
  assert.doesNotMatch(rain.toLowerCase(), /cinematic|epic|unlock/);
});

// ---------------------------------------------------------------- the run list (26.10)
test("a weather run is named by its light; a rain run still says Rain on", () => {
  const t = { kind: "rain", id: "S02" };
  assert.equal(runLabel({ target: t }), "Rain on S02");
  assert.equal(runLabel({ target: t, what: "weather", effects: { time: { on: true, preset: "blue_hour", to: null } } }), "Blue hour on S02");
  assert.equal(runLabel({ target: t, what: "weather", effects: { time: { on: true, preset: "golden_hour", to: "blue_hour" } } }), "Golden hour → blue hour on S02");
  assert.equal(runLabel({ target: t, what: "weather", effects: { time: { on: true, preset: "night", to: null }, rain: { on: true } } }), "Night and rain on S02");
  assert.equal(runLabel({ target: t, what: "weather" }), "Weather and light on S02");
  assert.deepEqual(arrivalOf({ target: t, what: "weather", result: { shot: "S02", n: 4 } }), { kind: "clip", shot: "S02", n: 4 });
});

// ---------------------------------------------------------------- the real card, on the stand-in page
const BOX = { left: 10, top: 20, width: 292, height: 518 };
const REG = registryCard();
const BASE = { shot: "S01", take: 1, from_rain: null, width: 768, height: 1344, frames: 121, map_saved: false, settings: { amount: 1, wind: 1, splashes: 1, in_front: true, cutout: true }, seed: 7, blocked: "", job: null,
  confirm: "RAIN", minutes: "about 4 minutes", notes: [], vision_on: true, cut: { checked: true, frame: null, words: "" }, strip_w: 480, can: ["cutout", "body", "full"], bodies: {}, cutout_new: null, result: null,
  vision: { installed: true, on: true, masks: "ready", depth: "ready", fine: "ready", fine_why: "", words: "" }, map: { v: 1, width: 768, height: 1344, shapes: [] } };
const LOOK = { can: ["cutout", "body", "full"], can_look: true, effects: REG, presets: REG.presets, look_engine: REG.engine, confirm_look: "WEATHER", look_kinds: [{ id: "sky", word: "Sky" }, { id: "light", word: "Light" }],
  look_last: null, scene_look: null, scene_light: { scene: "1", light: "DAY" }, time_lights: { night: "NIGHT", moonlit_night: "NIGHT", blue_hour: "DUSK", brighter: "DAY" }, look_study: null,
  minutes_look: "about 1 minute", five: [0, 30, 60, 90, 120] };

async function open(more = {}, answers = {}, base = { ...BASE, ...LOOK }) {
  const c = { toasts: [] }, made = { blobs: [], freed: [] };
  const server = async (call) => {
    const key = call.path.split("/").pop();
    const a = answers[key] && answers[key](call);
    if (a) return a;
    if (key === "rain_card") return { ok: true, card: structuredClone({ ...base, ...more }) };
    if (key === "rain_gate") return { ok: true, blocked: "", cut: null };
    if (key === "rain_camera") return { ok: true, camera: null };
    if (key === "rain_status") return { ok: true, job: null };
    return { ok: true };
  };
  const page = install(server), doc = page.document, fetched = globalThis.fetch;
  globalThis.fetch = async (url, opts) => { const r = await fetched(url, opts); return { ...r, blob: async () => ({ from: String(url) }) }; };
  globalThis.Image = class { decode() { return Promise.resolve(); } };
  URL.createObjectURL = (b) => { const u = `blob:${made.blobs.length}:${b.from}`; made.blobs.push(u); return u; };
  URL.revokeObjectURL = (u) => made.freed.push(u);
  const { openRain } = await import("../../web/ads/rain.js");
  const ask = async (path, opts) => { const j = await (await fetch(path, opts)).json(); if (!j.ok) throw new Error(j.error); return j; };
  const dialog = (title, body, actions) => {
    const bg = doc.createElement("div"), box = doc.createElement("div"), head = doc.createElement("h2");
    box.className = "ads-dialog"; head.textContent = title; box.append(head, body, ...actions); bg.append(box); doc.body.append(bg);
    return bg;
  };
  const d = openRain({ S: { name: "Film" }, get: (p) => ask(p), post: (p, b) => ask(p, { method: "POST", body: JSON.stringify(b) }), reload: async () => {}, toast: (t) => c.toasts.push(t), dialog, watchRuns() {} }, { id: "S01" }, 1);
  await settle(20);
  for (const p of d.querySelectorAll(".frame")) { const o = p.querySelector("svg"); o.clientWidth = BOX.width; o.getBoundingClientRect = () => ({ ...BOX }); }
  const fire = (el, type) => { const e = new page.Ev(type, { bubbles: true, cancelable: true }); el.dispatchEvent(e); return e; };
  return Object.assign(c, { page, d, fire, made,
    posts: () => page.calls.filter((x) => x.method !== "GET"),
    box: (name) => d.querySelector(`[aria-label="${name}"]`),
    part: (p) => d.querySelector(`[data-part="${p}"]`),
    mode: (id) => d.querySelector(`.modes [data-mode="${id}"]`),
    rows: () => d.querySelectorAll(".modes button").map((b) => [b.getAttribute("data-mode"), b.getAttribute("data-state"), b.getAttribute("aria-pressed"), b.disabled]),
    go: () => d.querySelector(".ads-btn.is-main"),
    state: () => texts(d.querySelector('[data-part="state"]')),
    says: () => texts(d.querySelector(".ads-why")),
    pick: (name, v) => { const el = d.querySelector(`[aria-label="${name}"]`); el.value = v; fire(el, "change"); },
    tick: (name, on) => { const el = d.querySelector(`[aria-label="${name}"]`); el.checked = on; fire(el, "change"); },
    type: (name, v) => { const el = d.querySelector(`[aria-label="${name}"]`); el.value = v; fire(el, "input"); } });
}
const shut = (c) => button(c.d, "Close").click();
const nameOf = (c) => c.go().querySelector("span.ellipsis").textContent;
const sentTo = (c, name) => c.posts().filter((x) => x.path.endsWith(name));

test("the card is Weather and light on the shot and take, keeps is-rain, and lists every mode with its phase", async () => {
  const c = await open();
  assert.equal(c.d.querySelector("h2").textContent, "Weather and light on S01, take 1");
  assert.ok(c.d.querySelector(".ads-dialog").classList.contains("is-rain"));
  assert.ok(c.d.querySelector(".ads-rain .cols .left"));
  assert.ok(c.d.querySelector(".ads-seg.modes"));
  assert.deepEqual(c.rows(), [["time", "off", "false", false], ["sky", "later", "false", true], ["lights", "later", "false", true], ["air", "later", "false", true],
    ["rain", "on", "true", false], ["rays", "later", "false", true]]);
  assert.deepEqual(c.d.querySelectorAll(".modes button").map((b) => texts(b.querySelector(".t-meta"))), ["off", "later", "later", "later", "on", "later"]);
  assert.equal(texts(c.part("later")), "Not in this version yet: Sky; Lights; Air; Rays and glow.");
  assert.equal(nameOf(c), "Add rain as a new draft take");
  assert.deepEqual(c.posts(), []);
  shut(c);
});

test("Start from lists the presets with their phase: the later ones are there, and cannot be chosen", async () => {
  const c = await open();
  const opts = c.box("Start from").querySelectorAll("option");
  assert.deepEqual(opts.map((o) => [o.getAttribute("value"), o.textContent, o.hasAttribute("disabled")]), [["as_shot", "As shot", false], ["golden_hour", "Golden hour", false],
    ["blue_hour", "Blue hour", false], ["storm_light", "Storm light", false], ["brighter", "Brighter", false], ["night", "Night (a later version)", true], ["moonlit_night", "Moonlit night (a later version)", true]]);
  const to = c.box("Over the clip").querySelectorAll("option");
  assert.deepEqual(to.map((o) => o.textContent), ["Stays", "Changes to As shot", "Changes to Golden hour", "Changes to Blue hour", "Changes to Storm light", "Changes to Brighter",
    "Changes to Night (a later version)", "Changes to Moonlit night (a later version)"]);
  assert.equal(c.box("Ease").disabled, true);
  assert.equal(texts(c.part("ease-why")), "Ease is used only when the light changes over the clip.");
  shut(c);
});

test("seeing a mode sends nothing and turns nothing on", async () => {
  const c = await open();
  c.mode("time").click();
  await settle();
  assert.deepEqual(c.rows().map((r) => r.slice(0, 3)), [["time", "off", "true"], ["sky", "later", "false"], ["lights", "later", "false"], ["air", "later", "false"], ["rain", "on", "false"], ["rays", "later", "false"]]);
  assert.equal(c.box("Use Time of day").checked, false);
  assert.equal(nameOf(c), "Add rain as a new draft take");
  assert.match(texts(c.part("mode")), /Changes the light of the whole picture, frame by frame, from its own colours\. Nothing is drawn\./);
  c.mode("sky").click();   // a later mode cannot be pressed
  c.mode("rain").click();
  c.mode("time").click();
  await settle();
  assert.deepEqual(c.posts(), []);
  assert.equal(c.page.calls.filter((x) => x.method !== "GET").length, 0);
  shut(c);
});

test("each setting is a slider with a number box beside it, both named, and one moves the other", async () => {
  const c = await open();
  c.mode("time").click();
  for (const w of ["Exposure", "Warmth", "Tint", "Colour", "Night look", "Highlights kept", "Darker edges", "Grain", "Strength"]) {
    const s = c.box(w), n = c.box(`${w}, as a number`);
    assert.ok(s && n, w);
    assert.deepEqual([s.getAttribute("type"), n.getAttribute("type")], ["range", "number"], w);
    assert.equal(s.closest(".pair"), n.closest(".pair"), w);
  }
  c.type("Exposure", "-1.2");
  assert.equal(c.box("Exposure, as a number").value, "-1.2");
  c.type("Warmth, as a number", "33");
  assert.equal(c.box("Warmth").value, "33");
  assert.equal(c.box("Use Time of day").checked, false);   // a setting is not a choice to use it
  shut(c);
});

test("a start chosen turns the time of day on; with rain still on the card says why it cannot run, and Rain's Use clears it", async () => {
  const c = await open();
  c.pick("Start from", "blue_hour");
  await settle();
  assert.equal(c.box("Use Time of day").checked, true);
  assert.equal(c.box("Exposure").value, "-1.4");
  assert.equal(nameOf(c), "Add as a new draft take");
  assert.equal(c.go().disabled, true);
  assert.equal(c.state(), "Rain with a time of day is not in this version yet: choose Time of day or Rain.");
  c.mode("rain").click();
  c.tick("Use Rain", false);
  await settle();
  assert.equal(c.go().disabled, false, c.state());
  assert.equal(nameOf(c), "Add as a new draft take");
  assert.equal(texts(c.part("order")), "Drawn in this order: Blue hour.");
  assert.equal(texts(c.part("sound")), "The sound is the take's own, unchanged: a night keeps the dusk's sounds.");
  assert.equal(texts(c.part("scene-light")), "Scene 1 says DAY. This take will be graded to blue hour. The scene's words, and the words of the next clip, still say day.");
  assert.equal(texts(c.part("minutes")), "about 1 minute");
  c.pick("Start from", "as_shot");
  await settle();
  assert.equal(c.go().disabled, true);
  assert.equal(c.state(), "Nothing to add: turn on Time of day or Rain.");
  assert.deepEqual(c.posts(), []);
  shut(c);
});

test("Over the clip opens Ease, and its words follow the change", async () => {
  const c = await open();
  c.pick("Start from", "golden_hour");
  c.pick("Over the clip", "blue_hour");
  await settle();
  assert.equal(c.box("Ease").disabled, false);
  assert.equal(texts(c.part("ease-why")), "");
  assert.deepEqual(c.box("Ease").querySelectorAll("option").map((o) => o.textContent), ["Even", "Late", "Early"]);
  c.mode("rain").click(); c.tick("Use Rain", false);
  await settle();
  assert.equal(texts(c.part("order")), "Drawn in this order: Golden hour → blue hour.");
  shut(c);
});

const running = (mode) => ({ status: "running", mode, shot: "S01", take: 1, stage: "drawing", done: 4, total: 10 });
test("one press sends WEATHER and the effects once, with no map; the toast says the light is being drawn", async () => {
  let job = null;
  const c = await open({}, { rain_run: () => ({ ok: true, job: (job = running("run")) }), rain_status: () => ({ ok: true, job }) });
  c.pick("Start from", "blue_hour");
  c.mode("rain").click(); c.tick("Use Rain", false);
  await settle();
  c.go().click(); c.go().click();
  await settle(30);
  const runs = sentTo(c, "rain_run");
  assert.equal(runs.length, 1);
  assert.equal(sentTo(c, "rain_map").length, 0);   // nothing of the map is saved for a light alone
  const b = runs[0].body;
  assert.equal(b.confirm, "WEATHER");
  assert.equal("map" in b, false);
  assert.deepEqual(b.effects.rain, { on: false });
  assert.deepEqual([b.effects.time.on, b.effects.time.preset, b.effects.time.to, b.effects.time.ease, b.effects.time.settings.ev], [true, "blue_hour", null, "even", -1.4]);
  assert.match(c.toasts[0], /^The light is being drawn\. /);
  await wait(500); await settle(10);
  assert.equal(c.state(), "The light is being drawn. You can stop it.");
  assert.equal(c.says(), "Drawing the light: 40%");
  shut(c);
});

test("rain alone, on a server that can draw the light, still sends RAIN and saves the map first", async () => {
  const shapes = [{ id: "s1", kind: "front", label: "Mira", points: [[300, 400], [500, 400], [500, 900]] }];
  const c = await open({ map: { v: 1, width: 768, height: 1344, shapes }, map_saved: true }, { rain_run: () => ({ ok: true, job: running("run") }) });
  c.go().click();
  await settle(30);
  const b = sentTo(c, "rain_run")[0].body;
  assert.equal(b.confirm, "RAIN");
  assert.deepEqual(b.effects, { rain: { on: true }, time: { ...b.effects.time, on: false } });
  assert.ok(b.map && b.map.shapes.length === 1);
  assert.match(c.toasts[0], /^Rain is being drawn\./);
  shut(c);
});

test("an older server gets the rain card as it was: no modes, no effects, its own word", async () => {
  const shapes = [{ id: "s1", kind: "front", label: "Mira", points: [[300, 400], [500, 400], [500, 900]] }];
  const c = await open({ map: { v: 1, width: 768, height: 1344, shapes }, map_saved: true }, { rain_run: () => ({ ok: true, job: running("run") }) }, BASE);
  assert.equal(c.d.querySelector(".modes"), null);
  assert.equal(c.d.querySelector("h2").textContent, "Add rain to S01, take 1");   // it can only add rain: its title says so
  assert.equal(texts(c.part("restart")), "Time of day is new. Restart ComfyUI to use this.");
  assert.equal(c.box("Start from"), null);
  assert.equal(c.part("compare"), null);
  assert.equal(button(c.d, "Preview five frames"), null);
  c.go().click();
  await settle(30);
  const b = sentTo(c, "rain_run")[0].body;
  assert.equal("effects" in b, false);
  assert.equal(b.confirm, "RAIN");
  shut(c);
});

test("a preview of the light shows as before and after, the clean frame under it, both on the picture", async () => {
  let job = null;
  const done = { status: "done", mode: "preview", shot: "S01", take: 1, frame: 0, file: "cache/rain/previews/look.png", cut_file: null, look: true, engine: "x", study: null };
  const c = await open({}, { rain_preview: () => ({ ok: true, job: (job = running("preview")) }), rain_status: () => ({ ok: true, job }) });
  c.pick("Start from", "storm_light");
  c.mode("rain").click(); c.tick("Use Rain", false);
  await settle();
  assert.deepEqual(c.part("compare").children, []);
  button(c.d, "Preview one frame").click();
  await settle(10);
  const p = sentTo(c, "rain_preview")[0].body;
  assert.equal(p.effects.time.preset, "storm_light");
  assert.equal("map" in p, false);
  job = done;
  await wait(500); await settle(20);
  const box = c.part("compare").querySelector(".ads-compare");
  assert.ok(box, "the compare box appears after a preview");
  assert.equal(box.hasAttribute("data-on-picture"), true);
  const [before, after] = box.querySelectorAll("img");
  assert.match(before.getAttribute("src"), /\/ads\/api\/shot\/rain_frame\?.*at=0.*full=1/);
  assert.match(after.getAttribute("src"), /^blob:.*look\.png/);
  assert.equal(before.getAttribute("alt"), "Frame 0 of take 1, as shot");
  assert.equal(c.d.querySelector(".frame.is-preview").hidden, true);   // the rain preview's picture is not used for the light
  assert.equal(c.says(), "Frame 0 with the new light. No take was written.");
  assert.deepEqual(sentTo(c, "rain_preview").length, 1);
  shut(c);
});

test("Preview five frames is off while rain is on, says why, and shows the five frames when they come", async () => {
  let job = null;
  const files = [0, 30, 60, 90, 120].map((f) => `cache/rain/previews/five_abc.${f}.png`);
  const c = await open({}, { rain_preview5: () => ({ ok: true, job: (job = running("preview5")) }), rain_status: () => ({ ok: true, job }) });
  const five = button(c.d, "Preview five frames");
  assert.equal(five.disabled, true);
  assert.equal(texts(c.part("five-why")), "Five frames are drawn without rain, because each frame of rain needs the frames before it. Turn Rain off, or preview one frame.");
  c.pick("Start from", "golden_hour");
  c.pick("Over the clip", "blue_hour");
  c.mode("rain").click(); c.tick("Use Rain", false);
  await settle();
  assert.equal(five.disabled, false);
  assert.equal(texts(c.part("five-why")), "");
  five.click(); five.click();
  await settle(10);
  assert.equal(sentTo(c, "rain_preview5").length, 1);
  assert.equal(sentTo(c, "rain_preview5")[0].body.effects.time.to, "blue_hour");
  job = { status: "done", mode: "preview5", shot: "S01", take: 1, files, frames: [0, 30, 60, 90, 120], engine: "x", study: null, look: true };
  await wait(500); await settle(30);
  const imgs = c.part("five").querySelectorAll("img");
  assert.equal(imgs.length, 5);
  assert.ok(imgs.every((im) => im.hasAttribute("data-on-picture")));
  assert.deepEqual(c.part("five").querySelectorAll("figcaption").map(texts), ["Frame 0", "Frame 30", "Frame 60", "Frame 90", "Frame 120"]);
  assert.match(imgs[2].getAttribute("src"), /^blob:.*five_abc\.60\.png/);
  shut(c);
});

test("a card opened on a weather take starts from its look, with rain off, and says what it opened", async () => {
  const last = { take: 4, effects: { time: { on: true, preset: "blue_hour", to: null, ease: "even", settings: { ...REG.presets.find((p) => p.id === "blue_hour").settings, strength: 0.5 } } }, time: { from: "blue_hour", to: "blue_hour" }, order: ["time"], words: "blue hour" };
  const c = await open({ from_rain: 4, take: 2, look_last: last });
  assert.equal(c.d.querySelector("h2").textContent, "Weather and light on S01, take 2");
  assert.equal(c.box("Use Time of day").checked, true);
  assert.equal(c.box("Strength").value, "0.5");
  assert.equal(c.box("Start from").value, "blue_hour");
  assert.deepEqual(c.rows().map((r) => r.slice(0, 3)).filter((r) => r[1] !== "later"), [["time", "on", "true"], ["rain", "off", "false"]]);
  assert.match(texts(c.d), /Take 4 already has blue hour\. This opens the clean take 2 it was made from, with the same settings\./);
  assert.equal(nameOf(c), "Add as a new draft take");
  shut(c);
});

test("Same look as another shot of the scene is a start, and says what it left out", async () => {
  const look = { shot: "S02", take: 7, words: "golden hour", effects: { time: { on: true, preset: "golden_hour", to: null, ease: "even", settings: { ...REG.presets.find((p) => p.id === "golden_hour").settings, strength: 0.8 } } }, left_out: ["Starts behind"] };
  const c = await open({ scene_look: look });
  const last = c.box("Start from").querySelectorAll("option").at(-1);
  assert.deepEqual([last.getAttribute("value"), last.textContent], ["same", "Same look as S02, take 7"]);
  c.pick("Start from", "same");
  await settle();
  assert.equal(c.box("Use Time of day").checked, true);
  assert.equal(c.box("Strength").value, "0.8");
  assert.match(texts(c.d), /Left out, because it names a shape in that take's map: Starts behind\./);
  shut(c);
});

test("the component sheet has the card's new states", async () => {
  await open();
  const { rainStates } = await import("../../web/ads/rain.js");
  const el = rainStates(), said = texts(el);
  for (const w of ["Weather and light", "The light is being drawn. You can stop it.", "Drawing the light: 40%", "Rain with a time of day is not in this version yet: choose Time of day or Rain.",
    "Nothing to add: turn on Time of day or Rain.", "Drawn in this order: Golden hour → blue hour.", "Not in this version yet: Sky; Lights; Air; Rays and glow.",
    "Five frames are drawn without rain", "Ease is used only when the light changes over the clip.", "The sound is the take's own, unchanged"]) assert.ok(said.includes(w), w);
  assert.equal(el.querySelectorAll(".ads-seg.modes button").length, 6);
  assert.equal(el.querySelectorAll(".pct").length, 3);   // the rain sheet's own checks still count three of each
  assert.equal(el.querySelectorAll('[aria-label="Cut-out only"]').length, 3);
});

// ---------------------------------------------------------------- the review's fixes
test("with only the light chosen, the state line and the progress bar say the light's words", async () => {
  const cut = { checked: true, frame: 70, kind: "cut", words: "This take cuts to another shot at frame 70. The rain map was drawn on the first shot, so rain cannot be laid past it. Make the take again as one shot." };
  const c = await open({ cut });
  assert.equal(c.state(), cut.words);   // rain is on: rain's words
  assert.equal(c.d.querySelector('[role="progressbar"]').getAttribute("aria-label"), "Rain progress");
  c.pick("Start from", "golden_hour");
  c.mode("rain").click(); c.tick("Use Rain", false);
  await settle();
  assert.equal(c.state(), "This take cuts to another shot at frame 70. Weather and light is laid on one shot at a time, so it cannot be laid on this take. Make the take again as one shot.");
  assert.equal(c.d.querySelector('[role="progressbar"]').getAttribute("aria-label"), "Weather and light progress");
  shut(c);
});

test("a run of the light does not become the card's rain result", () => {
  const src = read("../../web/ads/rain.js");
  assert.match(src, /if \(here && job\.status === "done" && job\.mode === "run" && job\.vision && job\.look !== true\) card\.result = /);
  assert.match(src, /const ran = here && job && job\.status === "done" && job\.mode === "run" && job\.vision && job\.look !== true \?/);
});

test("five frames keep the take's shape, and say when the settings have changed since", async () => {
  let job = null;
  const files = [0, 30, 60, 90, 120].map((f) => `cache/rain/previews/five_abc.${f}.png`);
  const c = await open({}, { rain_preview5: () => ({ ok: true, job: (job = running("preview5")) }), rain_status: () => ({ ok: true, job }) });
  c.pick("Start from", "golden_hour");
  c.mode("rain").click(); c.tick("Use Rain", false);
  await settle();
  button(c.d, "Preview five frames").click();
  await settle(10);
  job = { status: "done", mode: "preview5", shot: "S01", take: 1, files, frames: [0, 30, 60, 90, 120], engine: "x", study: null, look: true };
  await wait(500); await settle(30);
  const imgs = c.part("five").querySelectorAll("img");
  assert.equal(imgs.length, 5);
  assert.ok(imgs.every((im) => im.getAttribute("width") === "768" && im.getAttribute("height") === "1344"), "each picture reserves the take's shape");
  assert.equal(texts(c.part("five-stale")), "");
  c.pick("Start from", "blue_hour");
  await settle();
  assert.equal(texts(c.part("five-stale")), "The settings have changed since these five frames.");
  assert.equal(c.part("five").querySelectorAll("img").length, 5);   // still shown, and said to be older
  shut(c);
});

test("the open mode row's state word takes the pressed row's ink", () => {
  const css = read("../../web/ads/ads.css");
  assert.match(css, /\.ads-rain \.modes button\[aria-pressed="true"\] \.t-meta \{ color: var\(--tape-ink\); \}/);
});
