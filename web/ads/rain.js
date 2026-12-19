// AI Director Studio: Weather and light (it was Add rain). H3 does not reliably draw falling rain, so it is laid on a copy of a take, from a
// map you draw on its first frame. The map follows the camera. A time of day is a grade of the take's own colours, frame by frame (Phase 1;
// plan 26.12). A preview shows one frame (or five along the clip, for the light alone) and writes no take; the run is one press and lands as
// a new draft take. The source take is never changed, and nothing here keeps a take. Seeing a mode turns nothing on and sends nothing.
// A server from before Weather and light (no card.can_look) gets the rain card as it was, titled Add rain, with a line to restart ComfyUI.
import { h, btn, field, icon, compare } from "./ui.js";
import { mapEditor, picture, fetchPicture, free, zoomRow } from "./mapeditor.js";
import { KINDS, inFront, cutOut, rainSettings, mapProblem, sameMap, mapKey, cameraKey, savedWords, SETTING_CHANGED_WORDS, shapesKey, settingProblem, progress,
  STATE_WORDS, mergeSuggested, jobHere, cameraNotes, needsCameraWord, draftKey,
  USES_WORDS, visionLine, visionNotes, cardView, fitView, loadingWords, notShownWords, AGAIN_WORDS, sharpWords, drawAllowed, retryFrames, canDo, restartLine,
  cutoutView, cutoutLines, leftOut, newSwitchWords, withoutWords, previewView } from "./rain_logic.js";
import { canLook, shownModes, modeStates, cleanEffects, needWord, buttonWord, orderWords, registryCard, presetList, lookRestartLine, lightText, progressLabel } from "./look_logic.js";

// A map not saved yet stays in this browser, for this take: Escape or a press beside the card loses nothing.
const readDraft = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } };
const writeDraft = (k, m) => { try { if (m) localStorage.setItem(k, JSON.stringify(m)); else localStorage.removeItem(k); } catch { /* it only lasts while the card is open */ } };

// Under the preview: its frame, the Cut-out only tick and what that shows.
const underPreview = (onchange) => {
  const caption = h("p", { cls: "t-meta", "data-part": "caption" }), words = h("p", { cls: "t-meta", "data-part": "cut-words" });
  const tick = h("input", { type: "checkbox", "aria-label": "Cut-out only", onchange }), label = h("label", { cls: "ads-tick" }, tick, h("span", { cls: "t-meta" }, "Cut-out only"));
  return { tick, el: h("div", { cls: "below" }, caption, label, words), paint(v, can) {
    caption.textContent = v.caption;
    words.textContent = can ? v.words : "";
    label.hidden = !can;
    tick.disabled = !v.cut;
    if (!v.cut) tick.checked = false;
  } };
};
// Weather and light's own words (plan 26.12). nothing is rainrun.NOTHING and rain_worker.NOTHING, word for word (a test holds them equal).
export const LOOK_WORDS = {
  nothing: "Nothing to add: turn on Time of day or Rain.",
  rainWith: "Rain with a time of day is not in this version yet: choose Time of day or Rain.",
  five: "Five frames are drawn without rain, because each frame of rain needs the frames before it. Turn Rain off, or preview one frame.",
  fiveCut: "Five frames are not drawn on a take that changes to another shot.",
  ease: "Ease is used only when the light changes over the clip.",
  sound: "The sound is the take's own, unchanged: a night keeps the dusk's sounds.",
  uses: "The processor only, a frame at a time. ComfyUI always goes first.",
  running: "The light is being drawn. You can stop it.",
  toast: "The light is being drawn. You can close this card: the header shows how far it is. ComfyUI will stop it if it starts a render.",
};
const HOURS = ["NIGHT", "DAWN", "MORNING", "DAY", "DUSK"];   // the scene lights lint reads as an hour (lint.py HOURS)
// The mode list: one row each, what it is and whether it is on. Pressing a row only shows its block. A later one cannot be pressed.
const modeList = (rows, onpick) => h("div", { cls: "ads-seg modes", role: "group", "aria-label": "What to change" }, rows.map((r) => h("button", { type: "button", "data-mode": r.id,
  "data-state": r.state, "aria-pressed": String(r.seen), disabled: !r.shipped, title: r.shipped ? `Show the settings of ${r.word}. Seeing them does not turn it on.` : "Not in this version yet.",
  onclick: () => onpick(r.id) }, h("span", {}, r.word), h("span", { cls: "t-meta" }, r.state))));
const laterWords = (rows) => { const w = rows.filter((r) => !r.shipped).map((r) => r.word); return w.length ? `Not in this version yet: ${w.join("; ")}.` : ""; };
const orderLine = (c) => { const w = orderWords(c); return w ? `Drawn in this order: ${w}.` : ""; };
// A select whose later choices are listed and cannot be chosen.
const choices = (label, rows, value, onchange) => h("span", { cls: "ads-select" }, h("select", { "aria-label": label, onchange: (e) => onchange(e.target.value) },
  rows.map(([v, t, off]) => h("option", { value: v, selected: v === value, disabled: !!off }, t))), icon("down", 14));

// What was cut out and what was not. go(frame) moves the slider only.
const lineList = (rows, go) => (rows.length ? [h("ul", { cls: "ads-list" }, rows.map((r) => h("li", { style: r.warn ? { color: "var(--warn)" } : null }, icon(r.warn ? "alert" : "dot", 16),
  h("div", {}, h("span", {}, r.text), r.look != null && go ? btn(`Go to frame ${r.look}`, { quiet: true, title: "Moves the slider to that frame. Press Preview one frame to see it with rain.", onclick: () => go(r.look) }) : null))))] : []);

export function openRain(ctx, sh, takeN) {
  const { S, get, post, reload, toast, dialog } = ctx;
  const body = h("div", { cls: "ads-rain" }, h("p", { cls: "t-body dim" }, "Reading the take."));
  const why = h("span", { cls: "ads-why grow", "aria-live": "polite" });
  const q = (extra = {}) => new URLSearchParams({ name: S.name, id: sh.id, n: String(takeN), ...extra });
  let card = null, map = null, saved = null, camera = null, camInfo = null, camKey = null, job = null, timer = null, gateTimer = null, wasRunning = false, starting = false, camFor = null;
  const go = btn("Add rain as a new draft take", { main: true, disabled: true, icon: "rain", onclick: () => once(run) });
  const stop = btn("Stop", { onclick: () => stopRun() });
  stop.style.display = "none";
  const tidy = () => { for (const t of [timer, gateTimer]) clearTimeout(t); ed.tidy(); for (const got of [pv && pv.got, pv && pv.cut, ...(five ? five.got : [])]) free(got); pv = null; five = null; };
  const close = () => { tidy(); d.remove(); };
  const d = dialog(`Weather and light on ${sh.id}, take ${takeN}`, body, [why, stop, btn("Close", { onclick: close }), go], { stay: true });
  const gone = () => !d.isConnected;  // however it was closed: the button, Escape, or the page moving on
  d.querySelector(".ads-dialog").classList.add("is-rain");
  d.setAttribute("data-keep", "");
  d.addEventListener("mousedown", (e) => { if (e.target === d) close(); });

  // stays: a job's last line or error, or what a save left out. Only something newer takes its place, never an empty line (the gate
  // changed, or Done was pressed).
  let lasting = false;
  const say = (t, bad, stays = false) => { if (!t && lasting) return; lasting = stays; why.textContent = t || ""; why.style.color = bad ? "var(--warn)" : ""; };
  const inputs = { amount: null, wind: null, splashes: null, seed: null };
  const numbers = () => [["Amount", inputs.amount?.value], ["Wind", inputs.wind?.value], ["Splashes", inputs.splashes?.value]];
  const accept = h("input", { type: "checkbox", "aria-label": "Use this camera path anyway", onchange: () => paintGo() });
  const front = h("input", { type: "checkbox", "aria-label": "Rain passes in front", onchange: () => paintGo() });  // kept with this take's rain settings
  const vision = h("input", { type: "checkbox", "aria-label": "Follow the shapes and read depth with the vision models", onchange: () => paintGo() });
  const cutout = h("input", { type: "checkbox", "aria-label": "Cut people out", onchange: () => paintGo() }), cutoutWhy = h("p", { cls: "t-meta", "data-part": "cutout-why" });
  // ---- Weather and light (plan 26.12). look: the server can draw the light (card.can_look); fx: what the card would draw, kept whole
  // (a mode turned off keeps its settings); seen: the mode whose block is open, which is never the same as on.
  let look = false, fx = null, seen = "rain", five = null, fiveTurn = 0, lookStarted = false, fiveKey = null;
  const rainOn = () => !look || fx.rain.on;
  const effectsBody = () => ({ time: { ...fx.time, settings: { ...fx.time.settings } }, rain: { on: fx.rain.on } });
  const cleaned = () => { try { return { value: cleanEffects(effectsBody()), error: "" }; } catch (e) { return { value: null, error: e.message }; } };
  const lookProblem = () => {
    const c = cleaned();
    if (c.error) return c.error;
    const k = Object.keys(c.value);
    return !k.length ? LOOK_WORDS.nothing : c.value.rain && k.length > 1 ? LOOK_WORDS.rainWith : "";
  };
  const wordNow = () => { try { return needWord(effectsBody()); } catch { return "WEATHER"; } };   // never sent while the card shows a problem
  // a job of the light: its own words while it runs. A job found running when the card opens says nothing of what it draws.
  const lookJob = (j) => !!j && (j.look === true || j.mode === "preview5" || lookStarted);
  const sent = () => {
    const b = { name: S.name, id: sh.id, n: takeN, map, frame: ed.frame, seed: inputs.seed.value === "" ? undefined : Number(inputs.seed.value), accept_camera: accept.checked,
      vision: vision.checked, settings: rainSettings({ amount: inputs.amount.value, wind: inputs.wind.value, splashes: inputs.splashes.value, front: front.checked, cutout: cutout.checked }) };
    if (!look) return b;
    const out = { ...b, effects: effectsBody() };
    if (!fx.rain.on) delete out.map;   // the light alone: the server reads the map saved with the take, and nothing unsaved is sent
    return out;
  };
  // What a picture would be made from now (not which frame, and not the tick that only allows it), and what the vision step's line hangs on.
  const madeFrom = () => { const s = sent(); return JSON.stringify({ ...s, map: "map" in s ? mapKey(map) : null, frame: 0, accept_camera: false }); };
  const statusOf = () => JSON.stringify([shapesKey(map), vision.checked, cutout.checked]);

  // ---- the pictures: the frame with the map over it (web/ads/mapeditor.js), and the preview below. One view for both; it is never saved or sent
  const pre = picture("frame is-preview", "Preview");
  let pv = null, lastKey = null, turn = 0, cardShapes = "", resultKey = "";
  // What this card's own last preview, and its own last job, were started with. null for a job found when the card opens: the server does
  // not say what it was started with, so nothing here calls it this map's.
  let startKey = null, startStatus = null, startCam = null;
  let saveTurn = 0, camAgain = false, camWait = false;   // saveTurn is odd while a save of the map is on its way
  const frameUrl = (w) => "/ads/api/shot/rain_frame?" + q({ at: String(w.frame), ...(w.full ? { full: "1" } : {}) });
  // The map, the card and the job are this card's own, read by the editor when it needs them; it tells the card of every change.
  const ed = mapEditor({ get map() { return map; }, get card() { return card; }, get job() { return job; }, get camera() { return camera; }, get takeN() { return takeN; },
    kinds: KINDS, also: [pre], frameUrl, gone, say: (t, bad) => say(t, bad), said: () => why.textContent,
    paintGo: () => paintGo(), onChange: () => camLook(), onRefused: () => lookAtGate() });
  const camBox = h("div", { "data-part": "camera" });
  const paintCam = () => {
    const lines = cameraNotes(camInfo), must = needsCameraWord(camInfo);
    camBox.replaceChildren(...(lines.length ? [h("ul", { cls: "ads-list" }, lines.map((n) => h("li", { style: { color: "var(--warn)" } }, icon("alert", 16), h("span", {}, n))))] : []),
      ...(must ? [h("label", { cls: "ads-tick" }, accept, h("span", { cls: "t-meta" }, "Use this camera path anyway"))] : []));
  };
  // The camera's warning and the owner's tick are for the path that was measured: they go when something it is measured with changed, and only then.
  // Every path the card has been told of, by the camera key of the map it was measured with: going back to that map, by an undo, a cancelled
  // drag or Go back to the saved map, brings its warning back, never a tick given before.
  const known = new Map();
  const camLook = () => {
    const k = cameraKey(map), info = known.get(k) || null;
    if (k === camFor && info === camInfo) return;
    if (k !== camFor) accept.checked = false;
    camFor = k; camInfo = info; paintCam();
  };
  const camFound = (got, key) => {   // a new answer for that map: its warning anew, unticked
    if (!got || key == null) return;
    known.set(key, got);
    if (key === cameraKey(map)) { accept.checked = false; camFor = key; camInfo = got; paintCam(); }
  };
  const cutoutBox = h("div", { cls: "cutout", hidden: true }, h("label", { cls: "ads-tick", title: "Every In front shape without Camera, and every Moving shape, that can be followed well. The others are drawn as before, and named." }, cutout,
    h("span", { cls: "t-meta" }, "Cut people out: rain falls unbroken behind them, then their own pixels are laid back")), cutoutWhy);
  // ---- what can be pressed
  const bar = h("div", { cls: "bar", role: "progressbar", "aria-label": "Rain progress", "aria-valuemin": "0", "aria-valuemax": "100" }, h("span", {}));
  const state = h("p", { cls: "t-body", "data-part": "state" });
  const minutes = h("span", { "data-part": "minutes" }), visionSaid = h("p", { cls: "t-meta", "data-part": "vision" });  // one plain line on what the vision step did or will do
  const visionWarn = h("div", {}), cutoutSaid = h("div", { "data-part": "cutout" });
  const under = underPreview(() => paintPreview());
  const paintPreview = (key = madeFrom()) => {
    const v = previewView(pv, key), lit = !!(pv && pv.look);   // a preview of the light is shown as before and after, beside: never on the rain's picture
    pre.box.hidden = under.el.hidden = !v.shown;
    if (lit) pre.box.hidden = true;
    under.paint(v, canDo(card, "cutout") && !lit);
    const got = pv && !lit && (under.tick.checked ? pv.cut : pv.got);
    if (got && pre.image.getAttribute("href") !== got.url) pre.image.setAttribute("href", got.url);
    if (pv && !lit) pre.box.setAttribute("aria-label", `Preview of frame ${pv.frame} of take ${takeN}, ${under.tick.checked ? "the cut-out only" : "with rain"}`);
  };
  const dropCut = (why2) => { if (!pv) return; const was = pv.cut; pv = { ...pv, cut: null, gone: why2, vision: null }; paintPreview(); free(was); };   // only the newest preview's own cut-out may be shown, and its own lines
  const previewBtn = btn("Preview one frame", { icon: "image", onclick: () => once(preview) });
  const fiveBtn = btn("Preview five frames", { icon: "image", title: "The first frame, a quarter, the middle, three quarters and the last, small: how the light changes over the clip.", onclick: () => once(preview5) });
  const fiveWhy = h("p", { cls: "t-meta", "data-part": "five-why" });
  const cmp = h("div", { "data-part": "compare" }), fiveBox = h("div", { cls: "five", "data-part": "five", role: "group", "aria-label": "Five frames along the clip" });
  const fiveStale = h("p", { cls: "t-meta", "data-part": "five-stale", "aria-live": "polite" });   // five frames shown stay, and say when they are older than the settings
  const orderP = h("p", { cls: "t-meta", "data-part": "order" }), sceneP = h("p", { cls: "t-meta", "data-part": "scene-light" }), usesSpan = h("span", {}, USES_WORDS);
  let paintLook = () => {};   // set once the card is read and the light's controls are made
  const saveBtn = btn("Save the map", { onclick: () => once(saveMap) });
  const draft = () => draftKey(S.name, sh.id, takeN);
  const paintGo = () => {
    if (!map || !card || gone()) return;   // a closed card never writes the draft of the one opened after it
    writeDraft(draft(), sameMap(map, saved) ? null : map);
    // the light alone needs no map, no rain settings and no camera path: only what Weather and light can draw now
    const lp = look ? lookProblem() : "", problem = lp || (rainOn() ? mapProblem(map) || settingProblem(numbers()) : ""), here = jobHere(job, sh.id, takeN), p = here ? progress(job) : null;
    const f = ed.frame, v = !rainOn() ? cardView(card, job, problem, here, f) : cardView(card, job, problem, here, f, needsCameraWord(camInfo) && !accept.checked), st = v.state;
    const lit = look && !rainOn(), itsLight = st === "running" && here && lookJob(job);   // rain's words are never said of the light
    state.textContent = v.text;
    if (look) state.textContent = lightText(v, card, job, lit);   // the same as v.text unless the light is chosen alone, or the job out is the light's
    if (itsLight) state.textContent = LOOK_WORDS.running;
    bar.setAttribute("aria-label", progressLabel(look && (itsLight || (lit && st !== "running"))));
    fiveStale.textContent = five && five.key !== madeFrom() ? "The settings have changed since these five frames." : "";
    state.dataset.state = st;
    if (!card.vision.installed) vision.checked = false;
    vision.disabled = !card.vision.installed || st === "running";
    const moved = shapesKey(map) !== cardShapes, cv = cutoutView(card, map, vision.checked, moved);
    cutoutBox.hidden = !cv.shown;
    cutout.disabled = !cv.on || st === "running";   // its tick is the owner's, and stays
    cutoutWhy.textContent = cv.why;
    visionSaid.textContent = visionLine({ ...card, vision: { ...card.vision, on: vision.checked } }, here && startStatus === statusOf() ? job : null, { changed: moved, cutout: cv.shown && cutout.checked });
    paintResult(here, cv.on);
    const key = madeFrom();
    if (key !== lastKey) { lastKey = key; under.tick.checked = false; }   // Cut-out only is unticked by every change of the map or the settings
    paintPreview(key);
    state.style.color = v.warn ? "var(--warn)" : "";
    bar.hidden = st !== "running";
    if (p) { bar.firstChild.style.transform = `scaleX(${p.pct / 100})`; bar.setAttribute("aria-valuenow", String(p.pct)); say(lookJob(job) ? p.word.replace(/^Drawing the rain/, "Drawing the light") : p.word); }
    stop.style.display = st === "running" && !job.landing ? "" : "none";
    go.disabled = !v.go;
    previewBtn.disabled = !v.preview;  // before a cut only
    previewBtn.title = v.previewWords;
    ed.cutNote.textContent = v.cutNote;
    saveBtn.disabled = v.busy || !!mapProblem(map) || sameMap(map, saved);
    paintLook(v, problem);
    if (starting) go.disabled = previewBtn.disabled = saveBtn.disabled = fiveBtn.disabled = true;
    if (camWait && rainOn()) go.disabled = true;   // a preview found running has ended: the saved map's own path comes first
    clearTimeout(gateTimer);
    if (v.lookAgain) gateTimer = setTimeout(lookAtGate, 3000);  // when the render ends, the card says so by itself, with the take's cut
  };
  // What the newest rain take of this one really is, always, and under it what the preview on this card says: a preview never stands in
  // for a take, or hides its warnings. usable: Cut people out can be used. Drawn again only when something in it changed.
  const paintResult = (here, usable) => {
    const ran = here && job && job.status === "done" && job.mode === "run" && job.vision && job.look !== true ? { vision: job.vision, take: job.n } : null;   // a run of the light is no rain take
    const r = card.result || ran, seen = pv && pv.vision, line = (text, bad = false) => ({ text, warn: bad, look: null });
    const notes = (v) => visionNotes(v).map((text) => line(text, true)), cuts = (v, n) => (canDo(card, "cutout") ? cutoutLines(v, n) : []);
    const now = card.cutout_new && usable && cutout.checked ? card.cutout_new.take : null, all = r ? cuts(r.vision, r.take) : [];
    const rows = now == null ? all : [line(newSwitchWords(now)), ...all.filter((x) => x.text !== withoutWords(now))], warn = r ? notes(r.vision) : [];
    // the line on the vision step is the server's when the preview's own map is not known: what that preview did is said here
    const its = seen ? [...(pv.key == null && seen.words ? [line(seen.words)] : []), ...notes(seen), ...cuts(seen)] : [];
    const said = JSON.stringify([rows, warn, r && r.take, its, its.length && pv.frame]);
    if (said === resultKey) return;
    resultKey = said;
    const look = (k) => ed.setFrame(Math.min(k, card.frames - 1)), head = (text, style) => h("p", { cls: "t-meta", style }, text);
    visionWarn.replaceChildren(...(r && r.take != null && (rows.length || warn.length) ? [head(`Take ${r.take}, the rain take made from this one:`)] : []), ...lineList(warn));
    cutoutSaid.replaceChildren(...lineList(rows, look), ...(its.length ? [head(`Preview of frame ${pv.frame}:`, { marginTop: "8px" }), ...lineList(its, look)] : []));
  };
  const lookAtGate = async () => {
    if (gone()) return;
    try {
      const was = card.blocked, had = card.cut, g = await get("/ads/api/shot/rain_gate?" + q());
      card.blocked = g.blocked;
      if (g.cut) card.cut = g.cut;  // a card opened during a render had no cut yet
      if (!gone() && g.cut && g.cut.frame != null && (!had || had.frame == null)) await lookAgain();   // no vision step now: its time and its lines change too
      if (!gone() && was !== card.blocked) say("");
      if (!gone() && retryFrames(was, card.blocked)) ed.retry();
      if (!gone()) ed.paint();
    } catch { /* the next look */ }
    if (!gone()) paintGo();
  };

  // ---- talking to the server
  // After a job or a save the server's answer on this map is read again: the vision step's state, and the newest rain take's record.
  const lookAgain = async () => {
    try {
      const c = (await get("/ads/api/shot/rain_card?" + q())).card;
      card = { ...card, vision: c.vision, minutes: c.minutes, result: c.result || card.result, cutout_new: c.cutout_new };
      cardShapes = shapesKey(c.map_saved ? c.map : null);
      minutes.textContent = card.minutes;
      if (!gone()) paintGo();
    } catch { /* what the card knew stays */ }
  };
  const url = (file) => "/ads/api/shot/rain_preview_file?" + new URLSearchParams({ name: S.name, file, at: String(Date.now()) });
  // Before and after: the clean frame as shot, read from the take (a GET), under the preview of the light.
  const compareOf = (k, after) => {
    const box = compare(frameUrl({ frame: k, full: true }), after, `Frame ${k} of take ${takeN}, with the new light`);
    box.setAttribute("data-on-picture", "");
    box.querySelector("img").setAttribute("alt", `Frame ${k} of take ${takeN}, as shot`);
    box.style.aspectRatio = `${card.width} / ${card.height}`;
    return box;
  };
  const showPreview = async (j) => {
    const key = startKey, mine = turn;
    let got = null, cut = null;
    try { got = await fetchPicture(url(j.file)); } catch (e) { if (!gone() && mine === turn) { dropCut("The new preview could not be shown."); say(e.message, true, true); } return; }
    try { if (j.cut_file) cut = await fetchPicture(url(j.cut_file)); } catch { /* said beside the tick */ }   // only the picture this job says it made
    if (gone() || mine !== turn) { free(got); free(cut); return; }   // another preview began while this one was read
    const was = pv;
    pv = { frame: j.frame, key, got, cut, vision: j.vision, cutout: j.vision && j.vision.cutout, gone: "", look: j.look === true };
    if (look) cmp.replaceChildren(...(pv.look ? [compareOf(j.frame, got.url)] : []));
    paintGo();
    if (was) { free(was.got); free(was.cut); }
    say(pv.look ? `Frame ${j.frame} with the new light. No take was written.` : `Frame ${j.frame} with rain. No take was written.`, false, true);
  };
  // Five frames along the clip, small: only the newest five are shown, and only once all five are read.
  const showFive = async (j) => {
    const mine = fiveTurn, got = [];
    try { for (const file of j.files) got.push(await fetchPicture(url(file))); }
    catch (e) { got.forEach(free); if (!gone() && mine === fiveTurn) say(e.message, true, true); return; }
    if (gone() || mine !== fiveTurn) { got.forEach(free); return; }
    const was = five, at = j.frames || card.five || [];
    five = { got, frames: at, key: fiveKey };
    // width and height reserve the take's shape before each picture is read (Check the interface, check 5)
    fiveBox.replaceChildren(...got.map((g, i) => h("figure", {}, h("img", { src: g.url, alt: `Frame ${at[i]} with the new light`, width: card.width, height: card.height, "data-on-picture": "" }),
      h("figcaption", { cls: "t-meta t-mono" }, `Frame ${at[i]}`))));
    paintGo();
    if (was) was.got.forEach(free);
    say("Five frames with the new light, from the first to the last. No take was written.", false, true);
  };
  // The path of the map saved with the take, and its warning where that is still this map. The answer does not say which map it is for, so
  // one read while a save was on its way is used for neither: it is read again once the save has ended.
  const savedCam = async () => {
    const key = cameraKey(saved), at = saveTurn;
    try {
      const got = (await get("/ads/api/shot/rain_camera?" + q())).camera;
      if (gone()) return got;
      if (at === saveTurn && at % 2 === 0) camFound(got, key);
      else if (saveTurn % 2) camAgain = true;
      else return await savedCam();
      return got;
    } catch { return null; }
  };
  const watch = async () => {
    if (gone()) return;
    try { job = (await get("/ads/api/shot/rain_status?" + q())).job; } catch { /* the next look */ }
    if (gone()) return;
    if (job && job.status === "running") { wasRunning = true; paintGo(); timer = setTimeout(watch, 900); return; }
    if (!wasRunning) return;
    wasRunning = false;
    const here = jobHere(job, sh.id, takeN), ended = job, previewed = here && ended.status === "done" && ended.mode === "preview" && ended.file;
    if (here && job.status === "done" && job.mode === "run" && job.vision && job.look !== true) card.result = { take: job.n, vision: job.vision };   // the newest rain take now (a take of the light is not one)
    if (previewed) {   // its camera check is not a picture: it is used before the buttons are drawn, and from this job, whatever is pressed next
      camKey = ended.camera_key || camKey;
      camFound(ended.camera, startCam);
      camWait = startCam == null;   // started before this card was opened, with a map it does not know: only the saved map's own path is sure
    }
    paintGo();   // the job has ended: the buttons do not wait for its pictures
    if (here && job.mode === "preview" && !(job.status === "done" && job.file)) dropCut("The last preview did not finish, so it has no cut-out picture.");
    const fived = here && ended.status === "done" && ended.mode === "preview5" && Array.isArray(ended.files);
    if (previewed) {
      await showPreview(ended);
      if (gone()) return;
      if (camWait) { await savedCam(); camWait = false; if (gone()) return; }
      paintGo();
      try { camera = (await get("/ads/api/shot/rain_camera?" + q(camKey ? { key: camKey } : {}))).camera || camera; if (!gone()) ed.paint(); } catch { /* the map just does not follow */ }
    } else if (fived) {
      await showFive(ended);
      if (gone()) return;
    } else if (job && job.status === "done" && job.mode === "run") {
      say([`Take ${job.n} of ${job.shot} was added as a draft. Keep it if you like it.`, leftOut(job.vision)].filter(Boolean).join(" "), false, true);  // the page's watcher brings it in and says so
    } else if (here && job && job.error) say(job.error, true, true);
    await lookAtGate();
    if (job && job.status === "done") await lookAgain();
  };
  // One press at a time: from it until its request has ended nothing else is started or saved, also while Add rain saves the map first.
  const once = async (does) => {
    if (starting) return;
    starting = true;
    paintGo();
    try { await does(); } finally { starting = false; if (!gone()) paintGo(); }
  };
  const follow = () => { wasRunning = true; clearTimeout(timer); timer = setTimeout(watch, 400); };
  // What he changes while the save is on its way, or while the film is read again after it, is newer than what was saved: it stays, with
  // its draft, and the card says so. -> is all of the map saved? running: Add rain waits for it.
  const saveMap = async (running = false) => {
    const was = mapKey(map), told = ed.note.firstChild;
    const tell = () => { const same = sameMap(map, saved); say(savedWords(same, running), !same, !same); return same; };
    const over = () => { saveTurn += 1; if (camAgain && !gone()) { camAgain = false; savedCam().then(() => paintGo()); } };   // a path read meanwhile is read again
    saveTurn += 1;
    try {
      saved = (await post("/ads/api/shot/rain_map", { name: S.name, id: sh.id, n: takeN, map })).map;
      over();
      if (mapKey(map) === was) { map = JSON.parse(JSON.stringify(saved)); ed.drawList(); ed.paint(); }
      if (ed.note.firstChild === told) ed.note.replaceChildren();   // what it said is saved; a newer note (a suggestion) is not
      paintGo();
      const same = tell();
      await reload();
      lookAgain();
      return same && (sameMap(map, saved) || tell());
    } catch (e) { if (saveTurn % 2) over(); say(e.message, true); return false; }
  };
  const preview = async () => {
    const body = sent(), key = madeFrom(), status = statusOf(), cam = cameraKey(map);
    under.tick.checked = false;
    paintPreview();
    say("Starting the preview.");
    const lit = look && wordNow() !== "RAIN";
    try { job = (await post("/ads/api/shot/rain_preview", body)).job; lookStarted = lit; turn += 1; startKey = key; startStatus = status; startCam = cam; dropCut("A new preview is being made."); paintGo(); follow(); }
    catch (e) { say(e.message, true); }
  };
  // Five frames of the light alone (the server refuses them with rain on). They write no take, and keep the one job slot.
  const preview5 = async () => {
    const b = sent(), key = madeFrom();
    delete b.frame;
    say("Starting five frames.");
    try { job = (await post("/ads/api/shot/rain_preview5", b)).job; lookStarted = true; fiveTurn += 1; fiveKey = key; paintGo(); follow(); }
    catch (e) { say(e.message, true); }
  };
  const run = async () => {
    const key = madeFrom();
    if (rainOn() && !sameMap(map, saved) && !(await saveMap(true))) return;   // the light alone uses no unsaved map, so nothing is saved for it
    if (madeFrom() !== key) return say(SETTING_CHANGED_WORDS, true, true);   // the press was for what the card showed then
    const status = statusOf(), word = look ? wordNow() : card.confirm, lit = word !== "RAIN";   // RAIN for rain alone, WEATHER for the rest: one press sends it
    try { job = (await post("/ads/api/shot/rain_run", { ...sent(), confirm: word })).job; lookStarted = lit; startStatus = status; paintGo(); follow(); ctx.watchRuns(); toast(lit ? LOOK_WORDS.toast : "Rain is being drawn. You can close this card: the header shows how far it is. ComfyUI will stop it if it starts a render."); }
    catch (e) { say(e.message, true); }
  };
  async function stopRun() {
    try { job = (await post("/ads/api/shot/rain_stop", { name: S.name })).job; paintGo(); say(job && job.landing ? "Too late to stop: the take is being added." : "Stopping."); }
    catch (e) { say(e.message, true); }
  }
  const suggest = async () => {
    try {
      const r = await get("/ads/api/shot/rain_suggest?" + q(camKey ? { key: camKey } : {}));
      if (gone()) return;
      const added = mergeSuggested(map, r.map);  // beside what you drew: nothing of yours is replaced
      if (added && !ed.sel) ed.sel = map.shapes[map.shapes.length - 1].id;
      camLook(); ed.drawList(); ed.paint(); paintGo();
      ed.note.replaceChildren(`${added ? `${added} suggested shape${added === 1 ? "" : "s"} added, not saved.` : "Nothing new to suggest."} ${r.notes.join(" ")}`);
    } catch (e) { say(e.message, true); }
  };

  // ---- the light's controls (plan 26.12), made once the card is read. Right column, top to bottom: Start from, Over the clip, the mode list,
  // the chosen mode's block. `rainParts`: rain's own controls, which become the Rain mode's block. Sets paintLook. -> what to lay out.
  function lightControls(rainParts) {
    const reg = card.effects && Array.isArray(card.effects.effects) ? card.effects : registryCard(), presets = card.presets || presetList();
    const settingsOf = (id) => ({ ...((presets.find((x) => x.id === id) || {}).settings || {}) });
    const timeReg = reg.effects.find((x) => x.id === "time"), specs = timeReg.settings, wordOf = (id) => ((presets.find((x) => x.id === id) || {}).word || id).toLowerCase();
    const last = card.look_last && card.look_last.effects ? card.look_last.effects : null, lt = last && last.time;
    fx = { time: lt ? { on: true, preset: lt.preset, to: lt.to ?? null, ease: lt.ease || "even", settings: { ...settingsOf(lt.preset), strength: 1, ...lt.settings } }
      : { on: false, preset: "as_shot", to: null, ease: "even", settings: { ...settingsOf("as_shot"), strength: 1 } },
    rain: { on: last ? !!(last.rain && last.rain.on !== false) : true } };   // a card on a weather take starts from its look; otherwise as before, rain
    seen = fx.time.on ? "time" : "rain";
    const shownIds = shownModes(card), rowsNow = () => modeStates(effectsBody(), seen).filter((r) => shownIds.includes(r.id));
    // each setting: a slider and a number box, both named, each moving the other
    const pairs = {};
    const pair = (k, spec) => {
      const set = (raw, from) => {
        fx.time.settings[k] = raw === "" ? NaN : Number(raw);   // a box left empty is said in a sentence, never sent
        for (const el of [pairs[k].r, pairs[k].n]) if (el !== from) el.value = raw;
        paintGo();
      };
      const r = h("input", { type: "range", min: spec.lo, max: spec.hi, step: spec.step, value: fx.time.settings[k], "aria-label": spec.word, oninput: (e) => set(e.target.value, r) });
      const n = h("input", { type: "number", min: spec.lo, max: spec.hi, step: spec.step, value: fx.time.settings[k], "aria-label": `${spec.word}, as a number`, oninput: (e) => set(e.target.value, n) });
      pairs[k] = { r, n };
      const help = k === "ev" ? "In stops of light: -1 is half as bright." : k === "highlights" ? reg.highlights_words : k === "strength" ? "How much of the change is used: 0 is the take as shot." : "";
      return h("div", { cls: "ads-field" }, h("span", { cls: "t-meta" }, spec.word), h("div", { cls: "pair" }, r, n), help ? h("span", { cls: "t-meta dimmer" }, help) : null);
    };
    const showSettings = () => { for (const [k, { r, n }] of Object.entries(pairs)) { const x = fx.time.settings[k]; r.value = Number.isFinite(x) ? x : ""; n.value = Number.isFinite(x) ? x : ""; } };
    const useTime = h("input", { type: "checkbox", checked: fx.time.on, "aria-label": "Use Time of day", onchange: (e) => { fx.time.on = e.target.checked; paintGo(); } });
    const useRain = h("input", { type: "checkbox", checked: fx.rain.on, "aria-label": "Use Rain", onchange: (e) => { fx.rain.on = e.target.checked; paintGo(); } });
    const timeBlock = h("div", { cls: "ads-rain-mode", "data-mode": "time" },
      h("label", { cls: "ads-tick" }, useTime, h("span", { cls: "t-meta" }, "Use")),
      h("p", { cls: "t-meta" }, timeReg.help),
      Object.entries(specs).map(([k, spec]) => pair(k, spec)));
    const rainBlock = h("div", { cls: "ads-rain-mode", "data-mode": "rain" },
      h("label", { cls: "ads-tick" }, useRain, h("span", { cls: "t-meta" }, "Use")),
      h("p", { cls: "t-meta" }, (reg.effects.find((x) => x.id === "rain") || {}).help || ""), ...rainParts);
    const block = h("div", { "data-part": "mode" });
    // Start from: a preset (the later ones listed, not chosen), or the look of another shot of this scene
    const same = card.scene_look, startNote = h("p", { cls: "t-meta", "data-part": "start-note" });
    const later = (p) => (p.shipped ? p.word : `${p.word} (a later version)`);
    const start = choices("Start from", [...presets.map((p) => [p.id, later(p), !p.shipped]), ...(same ? [["same", `Same look as ${same.shot}, take ${same.take}`]] : [])], fx.time.preset, (v) => {
      if (v === "same" && same && same.effects && same.effects.time) {
        const t = same.effects.time;
        fx.time = { on: true, preset: t.preset, to: t.to ?? null, ease: t.ease || "even", settings: { ...settingsOf(t.preset), strength: 1, ...t.settings } };
        startNote.textContent = (same.left_out || []).length ? `Left out, because it names a shape in that take's map: ${same.left_out.join(", ")}.` : "";
      } else {
        fx.time = { ...fx.time, on: v !== "as_shot" || !!fx.time.to, preset: v, settings: { ...settingsOf(v), strength: 1 } };
        startNote.textContent = (presets.find((p) => p.id === v) || {}).note || "";
      }
      useTime.checked = fx.time.on; over.querySelector("select").value = fx.time.to || ""; ease.querySelector("select").value = fx.time.ease;
      showSettings(); see("time");   // a start is a time of day: its block is shown
    });
    const over = choices("Over the clip", [["", "Stays"], ...presets.map((p) => [p.id, `Changes to ${later(p)}`, !p.shipped])], fx.time.to || "", (v) => {
      fx.time.to = v || null;
      if (fx.time.to) fx.time.on = true;   // a change over the clip is a choice to use it
      useTime.checked = fx.time.on; see("time");
    });
    const ease = choices("Ease", (reg.eases || []).map((e) => [e.id, e.word]), fx.time.ease, (v) => { fx.time.ease = v; paintGo(); });
    const easeWhy = h("p", { cls: "t-meta", "data-part": "ease-why" });
    const see = (id) => { seen = id; block.replaceChildren(id === "time" ? timeBlock : rainBlock); paintGo(); };   // shows a block: turns nothing on
    const modes = modeList(rowsNow(), see);
    block.replaceChildren(seen === "time" ? timeBlock : rainBlock);
    paintLook = (v, problem) => {
      for (const r of rowsNow()) {
        const b = modes.querySelector(`[data-mode="${r.id}"]`);
        if (!b) continue;
        b.setAttribute("data-state", r.state); b.setAttribute("aria-pressed", String(r.seen)); b.querySelector(".t-meta").textContent = r.state;
      }
      const busy = v.busy || !!card.blocked, cutFrame = card.cut && card.cut.frame != null, c = cleaned();
      go.querySelector("span.ellipsis").textContent = buttonWord(effectsBody());
      ease.querySelector("select").disabled = !fx.time.to || v.state === "running";
      easeWhy.textContent = fx.time.to ? "" : LOOK_WORDS.ease;
      fiveBtn.disabled = busy || !!problem || fx.rain.on || cutFrame || (card.cut && card.cut.checked === false);
      fiveWhy.textContent = fx.rain.on ? LOOK_WORDS.five : cutFrame ? LOOK_WORDS.fiveCut : "";
      for (const el of [camBox, visionSaid, cutoutSaid, visionWarn]) el.hidden = !fx.rain.on;   // what rain's vision step says, only while rain is on
      minutes.textContent = fx.rain.on ? card.minutes : card.minutes_look || card.minutes;
      usesSpan.textContent = fx.rain.on ? USES_WORDS : LOOK_WORDS.uses;
      orderP.textContent = c.value ? orderLine(c.value) : "";
      // the scene's light words are never written: the card says when the end of the clip will say another light
      const t = c.value && c.value.time, end = t && (t.to || t.preset), says = end && (card.time_lights || {})[end], light = String((card.scene_light || {}).light || "").toUpperCase();
      sceneP.textContent = says && HOURS.includes(light) && says !== light
        ? `Scene ${card.scene_light.scene} says ${light}. This take will be graded ${t.to ? `from ${wordOf(t.preset)} to ${wordOf(t.to)}` : `to ${wordOf(end)}`}. The scene's words, and the words of the next clip, still say ${light.toLowerCase()}.` : "";
    };
    return [
      field("Start from", start, null), startNote,
      h("div", { cls: "three" }, field("Over the clip", over, null), field("Ease", ease, null)), easeWhy,
      modes, h("p", { cls: "t-meta", "data-part": "later" }, laterWords(rowsNow())),
      block];
  }

  (async () => {
    try { card = (await get("/ads/api/shot/rain_card?" + q())).card; } catch (e) { body.replaceChildren(h("p", { cls: "t-body", style: { color: "var(--warn)" } }, e.message)); return; }
    if (gone()) return;
    if (card.from_rain != null) takeN = card.take;
    look = canLook(card);
    const title = look ? `Weather and light on ${sh.id}, take ${takeN}` : `Add rain to ${sh.id}, take ${takeN}`;   // an older server can only add rain
    d.querySelector("h2").textContent = title; d.querySelector(".ads-dialog").setAttribute("aria-label", title);   // the dialog's name follows its heading (a rain take opens on its source take); d is the backdrop
    map = JSON.parse(JSON.stringify(card.map)); saved = card.map_saved ? JSON.parse(JSON.stringify(card.map)) : { shapes: [] }; job = card.job;
    const kept = readDraft(draft());
    if (kept && kept.width === map.width && kept.height === map.height && Array.isArray(kept.shapes) && !sameMap(kept, saved)) {
      map = kept;
      ed.note.replaceChildren("Your unsaved changes to this map are back. ", btn("Go back to the saved map", { quiet: true, onclick: () => { map = JSON.parse(JSON.stringify(card.map_saved ? card.map : { ...card.map, shapes: [] })); ed.sel = map.shapes[0]?.id ?? null; ed.drawing = null; ed.changed(); } }));
    }
    ed.sel = map.shapes[0]?.id ?? null;
    cardShapes = shapesKey(card.map_saved ? card.map : null);   // the map the server's answer on the vision step is for
    ed.start();   // every picture takes the take's shape, and the frame slider is made
    const num = (k, label, help) => { inputs[k] = h("input", { type: "number", min: 0, max: 2, step: 0.1, value: card.settings[k] ?? 1, "aria-label": label, oninput: () => paintGo() }); return field(label, inputs[k], help); };
    inputs.seed = h("input", { type: "number", min: 0, step: 1, value: card.seed, "aria-label": "Seed for the rain", oninput: () => paintGo() });
    minutes.textContent = card.minutes;
    cutout.checked = cutOut(card.settings);
    front.checked = inFront(card.settings);
    vision.checked = card.vision.installed && card.vision_on !== false;
    ed.drawList();
    camera = await savedCam();   // none: it follows the camera after a preview
    if (gone()) return;
    const fromLine = card.from_rain == null ? null : h("p", { cls: "t-meta" }, look && card.look_last && card.look_last.take === card.from_rain && card.look_last.words
      ? `Take ${card.from_rain} already has ${card.look_last.words}. This opens the clean take ${card.take} it was made from, with the same settings.`
      : `Take ${card.from_rain} already has rain. This opens the clean take ${card.take} it was made from, with the same settings.`);
    const rainParts = [
      h("p", { cls: "t-body" }, "Draw the map on the first frame: click to place points, drag a point to move it, double-click a point to take it out. A moving thing is drawn on the frame where you can see it. Scrub to see the map follow the camera."),
      h("div", { cls: "ads-prow" },
        ...ed.adders(),
        btn("Suggest a map", { quiet: true, title: "From the blocking and what moved. It is only a suggestion: check each shape.", onclick: suggest }), saveBtn),
      ed.note, ed.list, ed.kindHelp,
      h("div", { cls: "three" }, num("amount", "Amount", "How much rain"), num("wind", "Wind", "How far it leans"), num("splashes", "Splashes", "What lands")),
      h("label", { cls: "ads-tick", title: "On: the nearer rain is drawn in front of everything but a person. Off: all rain falls behind what is marked Dry, In front and Roof." }, front,
        h("span", { cls: "t-meta" }, "Rain passes in front: the nearer rain crosses roofs and posts, never a person")),
      h("label", { cls: "ads-tick", title: "SAM 2.1 small follows each shape through the take, and Video Depth Anything Small reads how far things are. Off, or not installed: the shapes follow the camera as before." }, vision,
        h("span", { cls: "t-meta" }, "Follow the shapes and read depth with the vision models")),
      cutoutBox];
    const facts = h("div", { cls: "ads-kv" }, h("span", { cls: "t-meta" }, "Size"), h("span", { cls: "t-mono" }, `${card.width} x ${card.height}, ${card.frames} frames`), h("span", { cls: "t-meta" }, "Time"), minutes,
      h("span", { cls: "t-meta" }, "Uses"), usesSpan);
    const notes = h("ul", { cls: "ads-list" }, card.notes.map((n) => h("li", {}, icon("dot", 16), h("span", {}, n))));
    if (!look) {   // a server from before Weather and light: the rain card, as it was
      ed.layout(pre.box, under.el);
      body.replaceChildren(h("div", { cls: "cols" }, ed.left,
        h("div", { cls: "right" }, fromLine,
          restartLine(card) || lookRestartLine(card) ? h("p", { cls: "t-meta", "data-part": "restart", style: { color: "var(--warn)" } }, restartLine(card) || lookRestartLine(card)) : null,
          ...rainParts,
          field("Seed", inputs.seed, "The same seed and settings give the same rain."),
          h("div", { cls: "ads-prow" }, previewBtn),
          camBox, state, visionSaid, bar, visionWarn, cutoutSaid, facts, notes)));
    } else {
      const lookParts = lightControls(rainParts);
      ed.layout(pre.box, cmp, under.el, fiveBox, fiveStale);
      body.replaceChildren(h("div", { cls: "cols" }, ed.left,
        h("div", { cls: "right" }, fromLine,
          restartLine(card) ? h("p", { cls: "t-meta", "data-part": "restart", style: { color: "var(--warn)" } }, restartLine(card)) : null,
          ...lookParts,
          field("Seed", inputs.seed, "The same seed and settings give the same rain and the same grain."),
          h("div", { cls: "ads-prow" }, previewBtn, fiveBtn), fiveWhy,
          camBox, state, visionSaid, bar, visionWarn, cutoutSaid, sceneP,
          card.look_study && card.look_study.words ? h("p", { cls: "t-meta", "data-part": "study" }, card.look_study.words) : null,
          facts, orderP, h("p", { cls: "t-meta", "data-part": "sound" }, LOOK_WORDS.sound), notes)));
    }
    camFor = cameraKey(map);
    ed.setView(fitView()); paintCam(); paintGo(); ed.loadFrame();
    // a card closed another way (Escape) is seen here too: its box is gone
    if (typeof ResizeObserver === "function") { const ro = new ResizeObserver(() => { if (gone()) { ro.disconnect(); tidy(); } else { ed.paint(); ed.ask(); } }); ro.observe(ed.pic.over); }
    if (job && job.status === "running") { follow(); ctx.watchRuns(); }
  })();
  return d;
}

// The card's states, for the component sheet (Check the interface measures them in both lights).
export function rainStates() {
  const row = (st, text) => h("p", { cls: "t-body", "data-state": st, style: { color: ["blocked", "failed", "cut", "unchecked"].includes(st) ? "var(--warn)" : null } }, text);
  const bar = h("div", { cls: "bar", role: "progressbar", "aria-label": "Example progress", "aria-valuenow": "40" }, h("span", { style: { transform: "scaleX(.4)" } }));
  const example = { cutout: { requested: true, used: true, words: "", shapes: [{ id: "s1", label: "Mira", cut: true, why: "", look: 54 }, { id: "s2", label: "Lamp", cut: false, why: "it is too small for a finer outline", look: null }],
    dry_beside: [{ dry: "Under the roof", cut: "Mira" }] } };
  const made = { frame: 60, key: "a", cut: true, cutout: example.cutout }, none = { ...made, cut: null, cutout: { ...example.cutout, used: false, shapes: example.cutout.shapes.slice(1) } };
  const previews = [[previewView(made, "a"), false], [previewView(made, "b"), true], [previewView(none, "a"), false]];   // Cut-out only off, on (and the map changed since), and unavailable
  return h("div", { cls: "ads-rain" }, h("p", { cls: "t-meta" }, "Add rain"),
    row("ready", STATE_WORDS.ready), row("no_map", STATE_WORDS.no_map), row("running", "Drawing the rain: 40%"), bar,
    row("running", "Following the shapes: 40%"), row("running", "Reading depth: 60%"), row("running", "Cutting people out: 40%"),
    h("p", { cls: "t-meta", "data-part": "vision" }, visionLine({ vision: { installed: true, on: true, masks: "to_make", depth: "to_make", fine: "to_make" } }, null, { cutout: true })),
    [fitView(), { z: 2.68, x: 0, y: 0 }, { z: 8, x: 0, y: 0 }].map((v) => { const r = zoomRow(); r.paint(v); return r.el; }),
    h("p", { cls: "t-meta" }, loadingWords(60)), h("p", { cls: "t-meta" }, sharpWords(60, "ComfyUI is rendering.")), h("p", { cls: "t-meta" }, previewView({ ...made, key: null }, "a").caption),
    [notShownWords(60, "ComfyUI is rendering.") + AGAIN_WORDS, savedWords(false, true), drawAllowed({ cut: { frame: 70 } }, 80).words].map((t) => h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, t)),
    previews.map(([v, on]) => { const u = underPreview(); u.paint(v, true); u.tick.checked = on; return u.el; }),
    lineList([...cutoutLines(example), ...cutoutLines(null, 3)], () => {}),
    h("p", { cls: "t-meta" }, USES_WORDS),
    row("elsewhere", "Rain is being added to S02, take 2. One at a time."),
    row("blocked", "ComfyUI is rendering. Rain waits until it has finished, because memory is at the limit. Nothing was started."), row("failed", STATE_WORDS.failed),
    row("unchecked", STATE_WORDS.unchecked),
    row("cut", "This take cuts to another shot at frame 70. The rain map was drawn on the first shot, so rain cannot be laid past it. Make the take again as one shot."),
    h("ul", { cls: "ads-list" }, h("li", { style: { color: "var(--warn)" } }, icon("alert", 16), h("span", {}, "The camera could not be followed through 3 of 174 frames (first at frame 40): a hard cut or a very fast move.")),
      h("li", { style: { color: "var(--warn)" } }, icon("alert", 16), h("span", {}, "Bench: its outline jumped in 6 of 174 frames, so it follows the camera instead."))),
    h("div", { cls: "kinds" }, KINDS.map((k) => h("span", { cls: "tape t-meta" }, k.word))),
    // Weather and light (plan 26.12): the mode list with one mode seen and another on, and the card's own lines
    ...lookStates(row));
}
// The light's part of the sheet. A mode seen is pressed; a mode on says on; the later ones cannot be pressed.
function lookStates(row) {
  const rows = modeStates({ time: { on: false, preset: "blue_hour" }, rain: { on: true } }, "time");
  const pair = (word, lo, hi, step, v) => h("div", { cls: "ads-field" }, h("span", { cls: "t-meta" }, word),
    h("div", { cls: "pair" }, h("input", { type: "range", min: lo, max: hi, step, value: v, "aria-label": `Example ${word}` }), h("input", { type: "number", min: lo, max: hi, step, value: v, "aria-label": `Example ${word}, as a number` })));
  return [h("p", { cls: "t-meta" }, "Weather and light"), modeList(rows, () => {}), h("p", { cls: "t-meta" }, laterWords(rows)),
    pair("Exposure", -4, 1.2, 0.05, -1.4), h("p", { cls: "t-meta", "data-part": "ease-why" }, LOOK_WORDS.ease),
    row("running", LOOK_WORDS.running), row("running", "Drawing the light: 40%"),
    row("no_map", LOOK_WORDS.rainWith), row("no_map", LOOK_WORDS.nothing),
    h("p", { cls: "t-meta" }, orderLine(cleanEffects({ time: { on: true, preset: "golden_hour", to: "blue_hour" } }))),
    h("p", { cls: "t-meta" }, LOOK_WORDS.five), h("p", { cls: "t-meta" }, LOOK_WORDS.sound), h("p", { cls: "t-meta" }, LOOK_WORDS.uses),
    h("p", { cls: "t-meta" }, "Scene 1 says DUSK. This take will be graded to blue hour. The scene's words, and the words of the next clip, still say dusk.")];
}
