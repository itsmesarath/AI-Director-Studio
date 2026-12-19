// Weather and light: the card's rules, with no page in them (tested with node --test). Nothing here sends or starts anything.
// The registry, the cleaner, the change over the clip and the words are ads/look.py's, held equal by tests/fixtures/look_registry.json
// and tests/fixtures/look_words.json. Change one, change both.

export const LOOK_ENGINE = "2026-12-03";
export const LOOK_V = 1;
export const EFFECT_V = { time: 1, sky: 1, lights: 1, air: 1, rays: 1, reflect: 1 };
export const SHIPPED = 1;   // the phase this version ships: an effect or a preset of a later phase is listed, and refused when asked for
export const ORDER = ["time", "sky", "lights", "air", "rain", "rays", "reflect"];
export const MODES = ["time", "sky", "lights", "air", "rain", "rays"];
export const EASES = ["even", "late", "early"];
const EASE_WORDS = { even: "Even", late: "Late", early: "Early" };
export const GRADE_KEYS = ["ev", "warmth", "tint", "sat", "night", "highlights", "vignette", "grain"];
export const HIGHLIGHTS_NO_SKY = 0.25;
export const HIGHLIGHTS_WORDS = "Keeps the sky bright too: turn on Sky for a darker sky.";

const num = (word, lo, hi, step, def, unit = "") => ({ kind: "number", word, lo, hi, step, default: def, unit });
const choice = (word, choices, def) => ({ kind: "choice", word, choices: choices.map(([id, w]) => ({ id, word: w })), default: def });

const TIME_SETTINGS = {
  ev: num("Exposure", -4, 1.2, 0.05, 0, "stops"),
  warmth: num("Warmth", -100, 100, 1, 0, "mired"),
  tint: num("Tint", -50, 50, 1, 0),
  sat: num("Colour", 0, 1.5, 0.05, 1),
  night: num("Night look", 0, 1, 0.05, 0),
  highlights: num("Highlights kept", 0, 1, 0.05, 0),
  vignette: num("Darker edges", 0, 1, 0.05, 0),
  grain: num("Grain", 0, 2, 0.05, 0),
  strength: num("Strength", 0, 1, 0.05, 1),
};
export const AS_SHOT = Object.fromEntries(GRADE_KEYS.map((k) => [k, TIME_SETTINGS[k].default]));

export const REGISTRY = {
  time: { word: "Time of day", phase: 1, over_people: true, needs: [], per_shape: false,
    help: "Changes the light of the whole picture, frame by frame, from its own colours. Nothing is drawn.", settings: TIME_SETTINGS },
  sky: { word: "Sky", phase: 2, over_people: false, needs: [], per_shape: false,
    help: "Darkens or recolours the sky, and the water that mirrors it. Only where the sky is found.",
    settings: { tol: num("Sky colour range", 0.5, 2, 0.05, 1), sky_ev: num("Sky exposure", -2, 1, 0.1, 0, "stops"),
      water_follows: { kind: "switch", word: "The water follows the sky", default: true } } },
  lights: { word: "Lights", phase: 2, over_people: true, needs: ["light", "depth"], per_shape: true,
    help: "Lamps, fires and windows lit in this take keep their flame and light what is near them.",
    settings: { source: choice("Source", [["lamp", "Oil lamp"], ["fire", "Fire"], ["bulb", "Bulb"], ["window", "Window"]], "lamp"),
      strength: num("Strength", 0, 2, 0.05, 1), reach: num("Reach", 0, 2, 0.05, 1), glow: num("Glow", 0, 2, 0.05, 1) } },
  air: { word: "Air", phase: 3, over_people: false, needs: ["depth"], per_shape: false,
    help: "Distance haze: far things fade into the colour of the sky. Never on people.",
    settings: { far: num("Far bank hidden", 0, 0.6, 0.01, 0.2), starts_behind: { kind: "shape", word: "Starts behind", default: null },
      colour: choice("Colour", [["sky", "As the sky"], ["neutral", "Neutral"]], "sky") } },
  rain: { word: "Rain", phase: 0, over_people: false, needs: [], per_shape: false,
    help: "Rain drawn from the map, as Add rain draws it. Its settings are rain's own.", settings: {} },
  rays: { word: "Rays and glow", phase: 3, over_people: false, needs: ["sky", "sun"], per_shape: false,
    help: "Rays of the sun or the moon through the leaves, and the glow round lamps.",
    settings: { strength: num("Strength", 0, 2, 0.05, 1), length: num("Length", 0, 2, 0.05, 1) } },
  reflect: { word: "Lamps in the water", phase: 3, over_people: false, needs: ["water", "light", "depth"], per_shape: false,
    help: "Lamps mirrored in the pond.", settings: { strength: num("Strength", 0, 2, 0.05, 1) } },
};
const SHORT_WORDS = { sky: "sky", lights: "lamps", air: "haze", rays: "rays", reflect: "lamps in the water" };

const preset = (word, phase, set = {}, more = {}) => ({ word, phase, settings: { ...AS_SHOT, ...set }, split: null, sky: null, needs: [], note: "", tuned: true, ...more });
const BLUE_SHADOWS = { shadows: [0.85, 0.95, 1.2], highlights: [1.0, 1.0, 1.0] };
export const PRESETS = {
  as_shot: preset("As shot", 1),
  golden_hour: preset("Golden hour", 1, { ev: 0.15, warmth: 40, sat: 1.1 }, { sky: { ev: 0, top: null, low: [1.25, 1.0, 0.7] } }),
  blue_hour: preset("Blue hour", 1, { ev: -1.4, warmth: -60, sat: 0.75, night: 0.15 }, { sky: { ev: 0.2, top: [0.7, 0.8, 1.25], low: [1.1, 0.85, 1.0] } }),
  storm_light: preset("Storm light", 1, { ev: -0.6, warmth: -15, sat: 0.7 }, { tuned: false }),
  brighter: preset("Brighter", 1, { ev: 0.6, warmth: 10, sat: 1.05 }, { note: "Reads as an overcast day; the dusk sky stays unless Sky is on." }),
  night: preset("Night", 2, { ev: -2.6, warmth: -20, sat: 0.35, night: 0.6, highlights: 0.5, grain: 0.6, vignette: 0.25 },
    { needs: ["sky"], split: BLUE_SHADOWS, sky: { ev: -0.6, top: null, low: null } }),
  moonlit_night: preset("Moonlit night", 2, { ev: -2.2, warmth: -30, sat: 0.3, night: 0.5, highlights: 0.7, grain: 0.6, vignette: 0.25 },
    { needs: ["sky"], split: BLUE_SHADOWS, sky: { ev: -0.3, top: [1.1, 1.1, 1.2], low: null }, tuned: false }),
};

// The new map kinds (Phase 2), told apart by dash and tape like rain's (rain_logic.js KINDS): never by colour.
export const LOOK_KINDS = [
  { id: "sky", word: "Sky", dash: "12 4 2 4", phase: 2, help: "The open sky, where it is not found by itself. Marked Is not, it closes the sky, for a far white wall." },
  { id: "light", word: "Light", dash: "2 3", phase: 2, help: "A lamp, a fire or a window lit in this take. Draw it tight round the flame. At night it keeps its own brightness and lights what is near it." },
];

const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const fail = (words) => { throw new Error(words); };

export function registryCard() {
  const card = { engine: LOOK_ENGINE, look_v: LOOK_V, effect_v: EFFECT_V, shipped: SHIPPED, order: ORDER, modes: MODES,
    eases: EASES.map((id) => ({ id, word: EASE_WORDS[id] })), highlights_no_sky: HIGHLIGHTS_NO_SKY, highlights_words: HIGHLIGHTS_WORDS,
    effects: ORDER.map((k) => ({ ...REGISTRY[k], id: k, shipped: REGISTRY[k].phase <= SHIPPED })),
    presets: Object.entries(PRESETS).map(([k, p]) => ({ ...p, id: k, shipped: p.phase <= SHIPPED })) };
  return JSON.parse(JSON.stringify(card));
}

// Every preset with its phase: the card lists the later ones as later.
export const presetList = () => registryCard().presets;

// ---------------------------------------------------------------- the effects, cleaned
function cleanValue(word, spec, v, m) {
  if (spec.kind === "number") {
    if (typeof v !== "number" || !Number.isFinite(v) || v < spec.lo || v > spec.hi) fail(`${word} is a number from ${spec.lo} to ${spec.hi}.`);
    return v;
  }
  if (spec.kind === "switch") {
    if (typeof v !== "boolean") fail(`${word} is on or off.`);
    return v;
  }
  if (spec.kind === "choice") {
    if (!spec.choices.some((c) => c.id === v)) fail(`${word} is not one of its choices.`);
    return v;
  }
  if (v === null) return null;   // a shape
  if (typeof v !== "string" || (m && !(m.shapes || []).some((s) => s.id === v))) fail(`${word} names a shape this map does not have.`);
  return v;
}

// Time of day made whole: the preset, the end of the clip, the ease and every setting (one left out takes the preset's value).
export function cleanTime(t, phase = SHIPPED) {
  const word = REGISTRY.time.word;
  if (!isObj(t)) fail(`${word} could not be read.`);
  for (const k of Object.keys(t)) if (!["on", "preset", "to", "ease", "settings"].includes(k)) fail(`${word} has no setting called ${k}.`);
  const p = has(t, "preset") ? t.preset : "as_shot";
  if (typeof p !== "string" || !has(PRESETS, p)) fail("Choose a time of day to start from.");
  if (PRESETS[p].phase > phase) fail(`${PRESETS[p].word} is not in this version yet.`);
  let to = t.to;
  if (to === undefined || to === null || to === "") to = null;
  else if (typeof to !== "string" || !has(PRESETS, to)) fail("Choose a time of day for the end of the clip.");
  else if (PRESETS[to].phase > phase) fail(`${PRESETS[to].word} is not in this version yet.`);
  if (to === p) to = null;
  const ease = has(t, "ease") ? t.ease : "even";
  if (!EASES.includes(ease)) fail("Ease is even, late or early.");
  let given = has(t, "settings") ? t.settings : {};
  if (given === null) given = {};
  if (!isObj(given)) fail(`The settings of ${word} could not be read.`);
  for (const k of Object.keys(given)) if (!has(TIME_SETTINGS, k)) fail(`${word} has no setting called ${k}.`);
  const base = { ...PRESETS[p].settings, strength: TIME_SETTINGS.strength.default };
  const settings = {};
  for (const [k, spec] of Object.entries(TIME_SETTINGS)) settings[k] = cleanValue(spec.word, spec, has(given, k) ? given[k] : base[k], null);
  return { on: true, preset: p, to, ease, settings };
}

function doesNothing(t, skyOn) {
  const s = t.settings;
  if (s.strength === 0) return true;
  for (const [p, vals] of [[t.preset, s], [t.to, t.to ? PRESETS[t.to].settings : null]]) {
    if (p === null) continue;
    if (GRADE_KEYS.some((k) => vals[k] !== AS_SHOT[k]) || PRESETS[p].split || (skyOn && PRESETS[p].sky)) return false;
  }
  return true;
}

function cleanOther(k, v, m) {
  const reg = REGISTRY[k];
  const word = reg.word;
  for (const key of Object.keys(v)) if (key !== "on" && !has(reg.settings, key) && !(reg.per_shape && key === "shapes")) fail(`${word} has no setting called ${key}.`);
  const out = { on: true };
  if (!reg.per_shape) {
    for (const [key, spec] of Object.entries(reg.settings)) out[key] = cleanValue(spec.word, spec, has(v, key) ? v[key] : spec.default, m);
    return out;
  }
  const shapes = has(v, "shapes") ? v.shapes : {};
  if (!isObj(shapes)) fail(`The shapes of ${word} could not be read.`);
  const ids = m ? (m.shapes || []).filter((s) => s.kind === "light").map((s) => s.id) : null;
  out.shapes = {};
  for (const [sid, row] of Object.entries(shapes)) {
    if (ids && !ids.includes(sid)) fail(`${word} names a shape this map does not have.`);
    if (!isObj(row)) fail(`${word} could not be read.`);
    for (const key of Object.keys(row)) if (!has(reg.settings, key)) fail(`${word} has no setting called ${key}.`);
    out.shapes[sid] = Object.fromEntries(Object.entries(reg.settings).map(([key, spec]) => [key, cleanValue(spec.word, spec, has(row, key) ? row[key] : spec.default, m)]));
  }
  return out;
}

// What to draw, cleaned: only what is on, in the pass's order. A body with no effects is an old page, which meant rain; otherwise rain is
// on only when it says so, so a cleaned body cleans to itself. As shot and
// strength 0 do nothing and are dropped. A later phase is refused. Throws an Error with the engine's sentence.
export function cleanEffects(e, m = null, phase = SHIPPED) {
  if (e === undefined || e === null) e = {};
  if (!isObj(e)) fail("The effects could not be read.");
  for (const k of Object.keys(e)) if (!has(REGISTRY, k)) fail(`The Studio has no effect called ${k}.`);
  const old = Object.keys(e).length === 0;
  const out = {};
  for (const k of ORDER) {
    const reg = REGISTRY[k];
    const v = has(e, k) ? e[k] : { on: old && k === "rain" };
    if (!isObj(v)) fail(`${reg.word} could not be read.`);
    const on = has(v, "on") ? v.on : k === "rain";
    if (typeof on !== "boolean") fail(`${reg.word} is on or off.`);
    if (!on) continue;
    if (reg.phase > phase) fail(`${reg.word} is not in this version yet.`);
    if (k === "time") out.time = cleanTime(v, phase);
    else if (k === "rain") {
      for (const key of Object.keys(v)) if (key !== "on") fail(`${reg.word} has no setting called ${key}.`);
      out.rain = { on: true };
    } else out[k] = cleanOther(k, v, m);
  }
  if (out.time && doesNothing(out.time, !!out.sky)) delete out.time;
  return out;
}

export const onlyRain = (e) => { const k = Object.keys(cleanEffects(e)); return k.length === 1 && k[0] === "rain"; };
// The confirm word one press sends: RAIN for rain alone (today's), WEATHER for anything else. The server refuses any other.
export const needWord = (e) => (onlyRain(e) ? "RAIN" : "WEATHER");
export function buttonWord(e) {
  let alone = false;
  try { alone = onlyRain(e); } catch { alone = false; }
  return alone ? "Add rain as a new draft take" : "Add as a new draft take";
}

// "Same look as": only the settings that name no shape, and the words of those left out.
export function copyable(e, phase = SHIPPED) {
  const c = cleanEffects(e, null, phase);
  const effects = {}, left_out = [];
  for (const k of ORDER) {
    if (!has(c, k) || k === "rain") continue;
    const reg = REGISTRY[k];
    if (reg.per_shape) { left_out.push(reg.word); continue; }
    const row = {};
    for (const [key, v] of Object.entries(c[k])) {
      const spec = k !== "time" && has(reg.settings, key) ? reg.settings[key] : null;
      if (spec && spec.kind === "shape") { if (v !== null) left_out.push(spec.word); continue; }
      row[key] = v;
    }
    effects[k] = row;
  }
  return { effects, left_out };
}

const presetWord = (p) => (has(PRESETS, p) ? PRESETS[p].word.toLowerCase() : String(p).replace(/_/g, " "));

// A take's few words: "rain" for a rain take, exactly as before; "night", "blue hour → night", "night, rain" for a weather take.
export function postWord(prov) {
  prov = isObj(prov) ? prov : {};
  const post = prov.post;
  const hasRain = prov.rain !== undefined && prov.rain !== null;
  if (!isObj(post)) return hasRain ? "rain" : "";
  const order = post.order || [];
  const t = post.time || {};
  const a = t.from;
  const b = t.to || a;
  const parts = [];
  if (order.includes("time") && a) parts.push(a === b ? presetWord(a) : `${presetWord(a)} → ${presetWord(b)}`);
  for (const k of order) if (has(SHORT_WORDS, k)) parts.push(SHORT_WORDS[k]);
  if (order.includes("rain") || hasRain) parts.push("rain");
  return parts.join(", ");
}

// ---------------------------------------------------------------- the change over the clip
export function ease(t, how = "even") {
  if (how === "late") return t * t;
  if (how === "early") return 1 - (1 - t) * (1 - t);
  return t * t * (3 - 2 * t);
}

const lum3 = (v) => 0.2126729 * v[0] + 0.7151522 * v[1] + 0.072175 * v[2];
function splitOf(p) {
  const s = p ? PRESETS[p].split : null;
  if (!s) return null;
  return Object.fromEntries(["shadows", "highlights"].map((part) => [part, s[part].map((c) => c / lum3(s[part]))]));
}

// The grade's settings at frame f of n, as the engine works them out: start preset at frame 0, end preset at the last, then moved from
// As shot by the strength. Both ends are reached exactly.
export function settingsAt(t, f, n) {
  const A = t.settings, to = t.to === undefined ? null : t.to, s = A.strength;
  let tt = 0;
  if (to !== null && n > 1) tt = ease(Math.min(Math.max(f, 0), n - 1) / (n - 1), t.ease || "even");
  const B = to !== null ? PRESETS[to].settings : null;
  const out = {};
  for (const k of GRADE_KEYS) {
    const v = B === null ? A[k] : (1 - tt) * A[k] + tt * B[k];
    out[k] = (1 - s) * AS_SHOT[k] + s * v;
  }
  const sa = splitOf(t.preset), sb = to !== null ? splitOf(to) : splitOf(t.preset);
  if (sa === null && sb === null) out.split = null;
  else {
    const one = [1, 1, 1];
    out.split = {};
    for (const part of ["shadows", "highlights"]) {
      const a = sa ? sa[part] : one, b = sb ? sb[part] : one;
      out.split[part] = [0, 1, 2].map((i) => (1 - s) * 1.0 + s * ((1 - tt) * a[i] + tt * b[i]));
    }
  }
  return out;
}

// ---------------------------------------------------------------- the mode list
function isOn(e, id) {
  const v = isObj(e) ? e[id] : undefined;
  if (v === undefined || v === null) return id === "rain" && !(isObj(e) && Object.keys(e).length);
  return isObj(v) && (has(v, "on") ? v.on === true : id === "rain");
}

// Each mode's row. Seeing a mode (its block open) is not turning it on; a mode of a later phase is never on.
export function modeStates(e, seen) {
  return MODES.map((id) => {
    const reg = REGISTRY[id], shipped = reg.phase <= SHIPPED, on = shipped && isOn(e, id);
    return { id, word: reg.word, phase: reg.phase, shipped, on, seen: id === seen, state: !shipped ? "later" : on ? "on" : "off" };
  });
}

// A server from before this says nothing about the light: the page then shows rain alone, as before. The light is said on its own
// (card.can_look), so rain's card.can stays ["cutout", "body", "full"] and every answer of the rain card is as it was.
export const canLook = (card) => !!card && card.can_look === true;
export const shownModes = (card) => (canLook(card) ? MODES.slice() : ["rain"]);
// What a card from an older server says under its title: it can only add rain until ComfyUI restarts.
export const lookRestartLine = (card) => (!card || canLook(card) ? "" : "Time of day is new. Restart ComfyUI to use this.");

// ---------------------------------------------------------------- the state line of the light (26.10): rain's words never said of the light
// The card's states are rain's (rain_logic.cardView). lit: only the light is chosen. A job out says what it draws (job.look), whatever is
// chosen. -> the sentence to show.
const LIGHT_UNCHECKED = "The Studio has not looked at this take for a cut to another shot yet, so Weather and light cannot start. It looks when ComfyUI is not rendering.";
const lightCut = (c) => {
  const lead = c.kind === "dissolve" ? `This take dissolves into another shot from frame ${c.frame} to frame ${c.end ?? c.frame}.` : `This take cuts to another shot at frame ${c.frame}.`;
  return `${lead} Weather and light is laid on one shot at a time, so it cannot be laid on this take. Make the take again as one shot.`;
};
// The gate's sentences (rainrun.gate) are rain's; the light waits for the same things. The one-at-a-time sentence names the job out, and stays.
const GATE_SWAPS = [
  [/^Rain is reading the shapes and depth on the graphics card\./, "The vision step is reading a take on the graphics card."],
  [/\bRain waits until\b/, "Weather and light waits until"],
  [/, then add rain\./, ", then press again."],
  [/, so rain was not started\./, ", so Weather and light was not started."],
  [/, and rain needs 2 GB\./, ", and Weather and light needs 2 GB."],
];
export const lightGate = (s) => GATE_SWAPS.reduce((t, [a, b]) => t.replace(a, b), String(s || ""));
export function lightText(v, card, job, lit) {
  const st = v.state, theirs = !!job && job.look === true;
  if (st === "running" && theirs) return "The light is being drawn. You can stop it.";
  if (st === "elsewhere" && theirs) return `Weather and light is being added to ${job.shot}, take ${job.take}. One at a time.`;
  if (!lit) return v.text;
  if (st === "cut" && card && card.cut && card.cut.frame != null) return lightCut(card.cut);
  if (st === "blocked") return lightGate(v.text);
  if (st === "unchecked") return LIGHT_UNCHECKED;
  return v.text;
}
export const progressLabel = (lit) => (lit ? "Weather and light progress" : "Rain progress");

// ---------------------------------------------------------------- the before and after slider (percent of the box from its left)
export function compareAt(clientX, left, width) {
  if (!(width > 0)) return 50;
  return Math.max(0, Math.min(100, ((clientX - left) / width) * 100));
}
export function compareKey(pct, key) {
  const to = { ArrowLeft: pct - 5, ArrowRight: pct + 5, Home: 0, End: 100 }[key];
  return to === undefined ? null : Math.max(0, Math.min(100, to));
}
export const compareView = (pct) => ({ cut: `${Math.round(pct * 10) / 10}%`, now: Math.round(pct) });

// ---------------------------------------------------------------- the words on the page (plan 26.10): page only, not in look.py
// "golden hour, rain" -> "Golden hour and rain": the look's few words as the start of a sentence.
const asLine = (parts) => {
  if (!parts.length) return "";
  const s = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0];
  return s[0].toUpperCase() + s.slice(1);
};
export const postLine = (prov) => { const w = postWord(prov); return w ? asLine(w.split(", ")) : ""; };

// What a Weather and light run is called in the run list, from the effects its run record keeps: "Blue hour", "Night and rain".
// A record it cannot read is "Weather and light". Never throws.
export function effectsWord(e) {
  if (!isObj(e)) return "Weather and light";
  const parts = [], on = (k) => isObj(e[k]) && e[k].on !== false;
  if (on("time") && has(PRESETS, e.time.preset)) {
    const a = e.time.preset, b = has(PRESETS, e.time.to) ? e.time.to : a;
    parts.push(a === b ? presetWord(a) : `${presetWord(a)} → ${presetWord(b)}`);
  }
  for (const k of ORDER) if (has(SHORT_WORDS, k) && on(k)) parts.push(SHORT_WORDS[k]);
  if (on("rain")) parts.push("rain");
  return asLine(parts) || "Weather and light";
}

// The card's "Drawn in this order: ..." from cleaned effects: "Golden hour → blue hour", "Blue hour, Rain". "" when nothing is on.
export function orderWords(c) {
  const parts = [];
  for (const k of ORDER) {
    if (!isObj(c) || !isObj(c[k])) continue;
    if (k === "time") { const a = c.time.preset, b = c.time.to || a; const w = a === b ? presetWord(a) : `${presetWord(a)} → ${presetWord(b)}`; parts.push(w[0].toUpperCase() + w.slice(1)); }
    else parts.push(REGISTRY[k].word);
  }
  return parts.join(", ");
}

// A take drawn on a copy (ui.laidOn's { kind, tag, line }), named by its light when its record has words for it: "t4 blue hour",
// "Blue hour added to take 2. ..."; a rain take with no look keeps its words exactly. `t` is the take.
export function withLight(laid, t) {
  const prov = (t && t.provenance) || {};
  if (!laid || !isObj(prov.post)) return laid;
  const w = postWord(prov);
  if (!w) return laid;
  return { ...laid, tag: ` ${w}`, line: laid.line.replace(/^.*? added to /, `${postLine(prov)} added to `) };
}
