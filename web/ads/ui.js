// AI Director Studio: the small UI kit. No framework, no side effects on import.
import { describe, findSame, putBack } from "./redraw_logic.js";
import { changeBand } from "./guard_logic.js";
import { compareAt, compareKey, compareView } from "./look_logic.js";

const SVG = "http://www.w3.org/2000/svg";

// ---- keeping your place across a redraw. The pages draw a region again whenever what it shows changes (a plan came
// back, a run arrived, a number was saved). The new region is built from the page's own state, so without this the
// field you are typing in is replaced by an empty copy, the focus falls to the page, and the scroll goes back to the top.
//   notePlace(box, scrollers)      before the redraw: the control in focus inside `box`, what is typed in it, each scroll
//   restorePlace(place, box, ...)  after it: the same scroll, the same control in focus, text not yet taken put back
// scrollers are selectors inside the box; "" is the box itself. `box` may be a new element the second time.
// A text box that scrolls by itself (the script, a prompt) keeps its own scroll too, found again by the same name
// as the focus is: no caller has to name it.
const CONTROLS = "input, textarea, select, button, [tabindex]";
const nameOf = (el) => el.getAttribute("aria-label") || el.getAttribute("title") || (el.tagName === "BUTTON" ? el.textContent.trim() : "") || el.getAttribute("placeholder") || "";
const brief = (els) => els.map((el) => ({ tag: el.tagName, name: nameOf(el) }));
const fieldOf = (el) => ({ kind: el.tagName === "SELECT" ? "select" : String(el.type || "").toLowerCase(), secret: el.type === "password",
  value: typeof el.value === "string" ? el.value : null, typed: typeof el.defaultValue === "string" && el.value !== el.defaultValue });
const scrollerOf = (box, sel) => (sel ? box.querySelector(sel) : box);

export function notePlace(box, scrollers = []) {
  if (!box) return null;
  const place = { tops: scrollers.map((s) => { const el = scrollerOf(box, s); return el ? el.scrollTop : 0; }), focus: null };
  const els = [...box.querySelectorAll(CONTROLS)], list = brief(els);
  place.inner = els.map((el, i) => (el.tagName === "TEXTAREA" && (el.scrollTop || el.scrollLeft) ? { want: describe(list, i), top: el.scrollTop, left: el.scrollLeft } : null)).filter((x) => x && x.want);
  const a = document.activeElement;
  if (a && a !== document.body && a !== box && box.contains(a)) {
    const want = describe(list, els.indexOf(a));
    if (want) {
      place.focus = { want, field: fieldOf(a), start: null, end: null };
      try { place.focus.start = a.selectionStart; place.focus.end = a.selectionEnd; } catch { /* not a text field */ }
    }
  }
  return place;
}

export function restorePlace(place, box, scrollers = []) {
  if (!place || !box) return;
  const f = place.focus, inner = place.inner || [];
  const els = f || inner.length ? [...box.querySelectorAll(CONTROLS)] : [], list = brief(els);
  if (f) {
    const el = els[findSame(list, f.want)];
    if (el && !el.disabled) {
      if (putBack(f.field, fieldOf(el))) {
        el.value = f.field.value;
        el.dispatchEvent(new Event("input", { bubbles: true }));  // the page's own state takes what the box shows
        // a browser reports a change only for text it saw typed into this very box, so it is reported when the box is left
        const tell = () => { el.removeEventListener("change", seen); el.dispatchEvent(new Event("change", { bubbles: true })); };
        const seen = () => el.removeEventListener("blur", tell);
        el.addEventListener("blur", tell, { once: true });
        el.addEventListener("change", seen, { once: true });
      }
      el.focus({ preventScroll: true });
      if (f.start != null && typeof el.setSelectionRange === "function") { try { el.setSelectionRange(f.start, f.end); } catch { /* a number box has no selection to set */ } }
    }
  }
  for (const s of inner) { const el = els[findSame(list, s.want)]; if (el) { el.scrollTop = s.top; el.scrollLeft = s.left; } }
  scrollers.forEach((s, i) => { const el = scrollerOf(box, s); if (el) el.scrollTop = place.tops[i]; });
}

// For a region whose own element stays and whose contents are drawn again.
export function keepPlace(box, scrollers, redraw) {
  const place = notePlace(box, scrollers);
  redraw();
  restorePlace(place, box, scrollers);
}

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "cls") el.className = v;
    else if (k === "style") Object.assign(el.style, v);
    else if (k === "vars") for (const [n, x] of Object.entries(v)) el.style.setProperty(n, x);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  add(el, kids);
  return el;
}
function add(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.append(k.nodeType ? k : document.createTextNode(String(k)));
  }
}

const PATHS = {
  code: "M8 6l-6 6 6 6M16 6l6 6-6 6M14 3l-4 18",
  palette: "M12 3a9 9 0 1 0 0 18h1.1a2.1 2.1 0 0 0 1.5-3.6 1.9 1.9 0 0 1 1.4-3.2h1.5c2.4 0 3.5-1.6 3.5-3.7C21 6.5 17 3 12 3ZM7 11h.6M10 7.5h.6M15 7.5h.6M7.5 15h.6",
  menu: "M3 6h18M3 12h18M3 18h12",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1",
  motion: "M2 8h7M5 12h2m-5 4h7M22 12a6 6 0 1 1-12 0 6 6 0 0 1 12 0Z",
  focus: "M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5",
  find: "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5",
  stage: "M3 5h18v13H3zM8 21h8M10 9l5 2.5-5 2.5z",
  split: "M12 2v20M8 5H3v14h5M16 5h5v14h-5",
  layers: "m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5",
  forward: "M5 5l11 7-11 7zM19 5v14",
  aperture:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM14 2.2l-5.8 10M21.5 9H10M18.6 19.5l-5.7-10M10 21.8l5.8-10M2.5 15H14M5.4 4.5l5.7 10",
  script:"M5 3h14v18H5zM8 7h8M8 11h6M8 15h8M8 18h4",
  cut:"M3 5h10v5H3zM11 14h10v5H11zM8 2v20M17 7h4M3 16h2",
  mark: "M4 11v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8zM4 11 3.2 8.1a2 2 0 0 1 1.4-2.5l13.5-3.7 1.3 4.8zM7.6 4.8l2.9 4.4M13.1 3.3l2.9 4.4",
  pen: "M12 20h9M16.4 3.6a2.1 2.1 0 0 1 3 3L7.4 18.6l-4 1 1-4z",
  check: "M20 6 9 17l-5-5", x: "M18 6 6 18M6 6l12 12", down: "m6 9 6 6 6-6", plus: "M12 5v14M5 12h14", minus: "M5 12h14",
  more: "M5 12h.01M12 12h.01M19 12h.01", right: "M5 12h14M12 5l7 7-7 7", chev: "m9 6 6 6-6 6", rights: "m6 17 5-5-5-5M13 17l5-5-5-5", bar: "M12 5v14",
  play: "m6 3 14 9-14 9z", pause: "M8 5v14M16 5v14", undo: "M9 14 4 9l5-5M4 9h10.5a5.5 5.5 0 0 1 0 11H11", redo: "m15 14 5-5-5-5M20 9H9.5a5.5 5.5 0 0 0 0 11H13",
  image: "M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM8.5 10a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM21 15l-5-5L5 21",
  person: "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  place: "M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0zM12 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  object: "M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16zM3.3 7 12 12l8.7-5M12 22V12",
  voice: "M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  folder: "M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-.9l-.8-1.2A2 2 0 0 0 7.9 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z",
  bringin: "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3",
  alert: "M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10zM9 12l2 2 4-4",
  sliders: "M21 4h-7M10 4H3M21 12h-9M8 12H3M21 20h-5M12 20H3M14 2v4M8 10v4M16 18v4",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z",
  panel: "M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM15 3v18",
  keys: "M4 6h16a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2zM6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8",
  film: "M4 3h16a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM7 3v18M17 3v18M3 8h4M3 12h18M3 16h4M17 8h4M17 16h4",
  dot: "M12 12h.01",
  rain: "M4 14.9A7 7 0 1 1 15.7 8h1.8a4.5 4.5 0 0 1 2.5 8.2M16 14v6M8 14v6M12 16v6",
  trash: "M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M10 11v6M14 11v6",
};

export function icon(name, size = 16) {
  const s = document.createElementNS(SVG, "svg");
  for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: size, height: size, fill: "none", stroke: "currentColor",
    "stroke-width": name === "more" || name === "dot" ? 3 : 1.75, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" })) s.setAttribute(k, v);
  const p = document.createElementNS(SVG, "path");
  p.setAttribute("d", PATHS[name] || PATHS.dot);
  s.append(p);
  return s;
}

// One-line drawings for empty workspaces. Each path draws itself once (pathLength 1, see ads.css).
const DRAW = {
  story: ["M44 28h56l20 20v84H44z", "M100 28v20h20", "M58 64h48|hi", "M58 80h48", "M58 96h34", "M58 112h42"],
  library: ["M36 34h40v70H36z", "M84 34h40v70H84z", "M56 62a8 8 0 1 0 0-16 8 8 0 0 0 0 16z|hi", "M42 96c2-14 26-14 28 0", "M90 92l12-16 10 10 6-6 6 8", "M36 116h88", "M36 128h56"],
  board: ["M26 40h30v54H26z", "M65 40h30v54H65z|hi", "M104 40h30v54h-30z", "M56 67h9", "M95 67h9", "M26 108h108", "M26 120h72"],
  cut: ["M24 44h112v36H24z", "M52 44v36", "M92 44v36|hi", "M24 96h70", "M24 110h112", "M24 124h40", "M104 124h32"],
  projects: ["M30 52h36l8 10h56v62H30z", "M30 52v-8h30l8 8", "M62 88h36|hi", "M80 70v36|hi"],
};
export function drawing(name) {
  const s = document.createElementNS(SVG, "svg");
  s.setAttribute("viewBox", "0 0 160 160");
  s.setAttribute("class", "draw");
  s.setAttribute("aria-hidden", "true");
  (DRAW[name] || DRAW.board).forEach((d, i) => {
    const [path, cls] = d.split("|");
    const p = document.createElementNS(SVG, "path");
    p.setAttribute("d", path);
    p.setAttribute("pathLength", "1");
    if (cls) p.setAttribute("class", cls);
    p.style.setProperty("--i", i);
    s.append(p);
  });
  return s;
}

export function btn(label, opts = {}) {
  const b = h("button", { cls: "ads-btn" + (opts.main ? " is-main" : "") + (opts.quiet ? " is-quiet" : "") + (opts.icon && !label ? " is-icon" : ""),
    type: "button", disabled: opts.disabled, title: opts.title, "aria-label": opts.label || (label ? null : opts.title), onclick: opts.onclick },
    opts.icon ? icon(opts.icon) : null, label ? h("span", { cls: "ellipsis" }, label) : null);
  return b;
}

export const STATE_WORD = { missing: "Missing", draft: "Draft", approved: "Approved", needs_redoing: "Needs redoing", running: "Running", failed: "Failed", words: "Words waiting" };
export function pill(state, title) {
  return h("span", { cls: "ads-pill", "data-state": state, title }, STATE_WORD[state] || state);
}

export function empty(draw, title, text, action) {
  return h("div", { cls: "ads-empty" }, drawing(draw), h("h2", { cls: "t-title" }, title), h("p", { cls: "t-body" }, text), action || null);
}

// Ask before a change drops the words in force (Phase 2, step 2). Every screen's change goes through the page's one
// `post`, which calls this when the server answers 409 with `drops`: one band, each line naming its shot, and two
// presses, Change it, and use the words from the fields (the request is sent again with use: "fields") or Don't change
// it. There is no "keep my prompt". `dialog` is the page's own (main.js); the dialog is not closed by a press beside it,
// and the focus is on the dialog, not on a button. -> a promise of true (change it) or false (don't, or the dialog was
// closed another way, such as Escape).
export function askDrops(dialog, drops) {
  const b = changeBand(drops);
  if (!b) return Promise.resolve(false);
  return new Promise((resolve) => {
    let over = false, watch = null;
    const done = (yes) => { if (over) return; over = true; if (watch) watch.disconnect(); d.remove(); resolve(yes); };
    const d = dialog(b.title, h("div", { cls: "ads-cutrow", "data-part": "drops-band", role: "alert" },
      h("p", { cls: "t-body", style: { color: "var(--warn)" } }, b.lead),
      h("ul", { cls: "ads-list" }, b.lines.map((l) => h("li", {}, icon("alert", 16), h("span", {}, l)))),
      h("p", { cls: "t-meta" }, b.after)),
    [btn(b.buttons[1], { quiet: true, onclick: () => done(false) }), btn(b.buttons[0], { onclick: () => done(true) })], { stay: true });
    if (d.parentNode && typeof MutationObserver !== "undefined") {
      watch = new MutationObserver(() => { if (!d.isConnected) done(false); });
      watch.observe(d.parentNode, { childList: true });
    }
  });
}

// A note said once in this browser (a per-viewer convenience, kept in localStorage under `ads.said`). Where the browser
// keeps nothing (a private window, blocked storage), the note is said each time.
const SAID = "ads.said";
const saidList = () => { try { const v = JSON.parse(localStorage.getItem(SAID) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; } };
export const saidOnce = (key) => saidList().includes(key);
export function markSaid(key) {
  const list = saidList();
  if (list.includes(key)) return;
  try { localStorage.setItem(SAID, JSON.stringify([...list, key].slice(-200))); } catch { /* said again next time */ }
}

export function field(label, input, help) {
  return h("label", { cls: "ads-field" }, h("span", { cls: "t-meta" }, label), input, help ? h("span", { cls: "t-meta dimmer" }, help) : null);
}

// The prompt on a run card: built by the app, yours to change before the run. m.prompt holds your wording (null = the built one).
// `last` is your wording from the newest run of the same thing; with `prefill` it is put back in the box.
// `built` is the prompt the Make button uses when nothing is typed: the prompt accepted in the Prompter when there is one
// (`accepted` true, or the words of its form: "in plain paragraphs"), else the one the app builds.
// `name` is the box's own name. A shot's inspector can hold two of these at once (the still's and the clip's): each has
// its own name, so a redraw finds the right one again (its scroll, the focus, what was typed).
// `lineOf(text)` (a shot's still and clip, Phase 1): the line under the box, from the server's one answer to which words
// are in force (editshot_logic.boxLine), so the card says what Edit the shot and the Prompter say.
export function promptEditor(m, built, last, prefill, accepted, name = "The prompt for this run", lineOf = null) {
  if (m.prompt == null && prefill && last) m.prompt = last;
  const area = h("textarea", { cls: "ads-prompt-edit", rows: 9, spellcheck: "false", "aria-label": name }, m.prompt != null ? m.prompt : built);
  const state = h("span", { cls: "t-meta", style: { flex: 1, minWidth: "160px" } });
  const back = btn(accepted ? "Back to the accepted prompt" : "Back to the built prompt", { quiet: true, onclick: () => { m.prompt = null; area.value = built; paint(); } });
  const mine = last ? btn("Use my wording from the last run", { quiet: true, onclick: () => { m.prompt = last; area.value = last; paint(); } }) : null;
  const paint = () => {
    const now = area.value.trim(), edited = now !== String(built).trim(), isLast = !!last && now === last.trim();
    state.textContent = lineOf ? lineOf(area.value) : !edited ? (accepted ? `Uses the prompt accepted in the Prompter${typeof accepted === "string" ? ", " + accepted : ""}. The engine gets this wording.` : "Built by the app. You can change the wording here.") : isLast ? "Your wording from the last run. The engine gets this." : "Edited by you. The engine gets this wording.";
    back.style.display = edited ? "" : "none";
    if (mine) mine.style.display = isLast ? "none" : "";
  };
  area.addEventListener("input", () => { m.prompt = area.value; paint(); });
  paint();
  return [h("p", { cls: "t-meta", style: { marginTop: "12px" } }, "The prompt"), area,
    h("div", { style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap", marginTop: "4px" } }, state, mine, back)];
}
export const promptToSend = (m, built) => (m.prompt != null && m.prompt.trim() && m.prompt.trim() !== String(built).trim() ? m.prompt : undefined);

// Back and forward between the pictures of one thing, oldest to newest. Every picture is kept; this only changes which one you are looking at.
export function stepper(versions, cur, show, word = "picture") {
  const list = versions.slice().sort((a, b) => a.n - b.n), i = list.findIndex((v) => v.n === cur.n);
  if (list.length < 2) return null;
  return h("div", { cls: "ads-stepper" },
    btn("", { icon: "undo", title: i > 0 ? `Back to the ${word} before` : `This is the first ${word}`, disabled: i <= 0, onclick: () => show(list[i - 1].n) }),
    btn("", { icon: "redo", title: i < list.length - 1 ? `Forward to the newer ${word}` : `This is the newest ${word}`, disabled: i >= list.length - 1, onclick: () => show(list[i + 1].n) }),
    h("span", { cls: "t-meta" }, `${word[0].toUpperCase() + word.slice(1)} ${i + 1} of ${list.length}. Every one is kept.`));
}

export function seconds(n) {
  const x = Math.round((Number(n) || 0) * 2) / 2;  // shots are timed in half seconds: 9.5 s is not "10 s"
  if (x >= 60) { const s = Math.round(x); return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`; }
  return `${Number.isInteger(x) ? x : x.toFixed(1)} s`;
}

// Before and after: the new picture sits on top, cut away from the left by the handle (drag it, the arrow keys in fives, Home and End).
// The maths is look_logic.js's (compareAt, compareKey, compareView), tested there.
export function compare(beforeUrl, afterUrl, alt) {
  // before / after: the new picture sits on top, cut away from the left by the handle
  const top = h("img", { src: afterUrl, alt, cls: "after", decoding: "async" });
  const handle = h("span", { cls: "handle", role: "slider", tabindex: 0, "aria-label": "Before and after: drag, or use the arrow keys", "aria-valuemin": 0, "aria-valuemax": 100 }, icon("rights", 12));
  const box = h("div", { cls: "ads-compare" }, h("img", { src: beforeUrl, alt: "The parent picture", decoding: "async" }), top, handle,
    h("span", { cls: "tag left t-meta" }, "Before"), h("span", { cls: "tag right t-meta" }, "After"));
  const set = (pct) => { const v = compareView(pct); box.style.setProperty("--cut", v.cut); handle.setAttribute("aria-valuenow", v.now); box.dataset.cut = pct; };
  const from = (e) => { const r = box.getBoundingClientRect(); set(compareAt(e.clientX, r.left, r.width)); };
  box.addEventListener("pointerdown", (e) => { box.setPointerCapture(e.pointerId); from(e); box.onpointermove = from; });
  box.addEventListener("pointerup", () => { box.onpointermove = null; });
  handle.addEventListener("keydown", (e) => { const to = compareKey(Number(box.dataset.cut || 50), e.key); if (to !== null) { set(to); e.preventDefault(); } });
  set(50);
  return box;
}

// A take drawn on a copy of another: Add rain (provenance.rain) and, from Weather and light, provenance.post. What its chip in the list
// of takes adds after "t4", and the line under it. null for a take an engine made. A take with provenance.rain reads word for word as it
// always has, also when it has provenance.post too (its light gets its own words in Phase 1); one with only provenance.post reads as
// weather and light. The next clip is always made from the clean take, whichever it is (cut.post_source on the server).
const CLEAN_TAKE = "The film uses this take when it is kept; the next clip is always made from the clean take.";
export function laidOn(t) {
  const p = (t && t.provenance) || {};
  if (p.rain) return { kind: "rain", tag: " rain", line: `Rain added to take ${p.rain.source.n}. ${CLEAN_TAKE}` };
  if (p.post) { const n = p.post.source && p.post.source.n; return { kind: "post", tag: " light", line: `Weather and light added to ${n != null ? `take ${n}` : "another take"}. ${CLEAN_TAKE}` }; }
  return null;
}
