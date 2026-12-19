// AI Director Studio: the interface checks that fail the build (docs/AI_DIRECTOR_STUDIO_UI_PLAN.md, section 10).
// runChecks(root) looks at what is on screen now; tour(api) walks every screen and adds the "nothing is sent" check.
const RAMP = [13, 14, 16, 20, 28, 40];
// Text drawn inside a picture that is scaled to fit (the rain map's labels: an SVG with a viewBox the size of the take) has
// its font size in the picture's own units, so "25.6 px" in the style is 13 px on screen. The size checked is the size
// seen: the style's size times the picture's scale, snapped to the ramp when layout rounding leaves it a hair off.
export function seenPx(px, scale) {
  const s = Number(scale) > 0 ? Number(scale) : 1;
  const v = Math.round(px * s * 10) / 10;
  if (s === 1) return v;
  const near = RAMP.find((r) => Math.abs(r - v) <= 0.3);
  return near ?? v;
}
function svgScale(el) {
  const s = el.closest && el.closest("svg");
  const vb = s && s.viewBox && s.viewBox.baseVal;
  if (!vb || !vb.width) return 1;
  const w = s.getBoundingClientRect().width;
  return w > 0 ? w / vb.width : 1;
}
const NAMES = {
  1: "The header is one 48 px row",
  2: "Nothing scrolls or spills sideways",
  3: "Text uses the six sizes, with at least three on a screen and none under 13 px",
  4: "No button changes size between its states",
  5: "Pictures hold their space before they load",
  6: "No default browser select or scroll bar",
  7: "Every control has a name and a focus ring",
  8: "Text contrast is at least 4.5:1",
  9: "With reduced motion, nothing moves for longer than 70 ms",
  10: "Opening and clicking through sends nothing that saves, queues or generates",
  11: "A dialog's buttons stay inside the window",
  12: "A key or a paste in the Studio does not reach the page underneath",
  13: "A redraw keeps your place: the scroll, the field you are in, an open dialog",
};
const TOUR_ONLY = ["10", "12", "13"];  // these need the tour: they press, type and redraw

const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden"; };
const ownText = (el) => [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
const label = (el) => (el.className && typeof el.className === "string" ? "." + el.className.split(" ")[0] : el.tagName.toLowerCase()) + (el.textContent ? ` "${el.textContent.trim().slice(0, 24)}"` : "");

function rgba(s) {
  const m = String(s).match(/rgba?\(([^)]+)\)/);
  if (!m) return null;
  const p = m[1].split(/[,/ ]+/).filter(Boolean).map(Number);
  return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
}
const over = (top, under) => ({ r: top.r * top.a + under.r * (1 - top.a), g: top.g * top.a + under.g * (1 - top.a), b: top.b * top.a + under.b * (1 - top.a), a: 1 });
function lum(c) { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b); }
function backdrop(el, root) {
  const stack = [];
  for (let n = el; n && n !== root.parentElement; n = n.parentElement) {
    const cs = getComputedStyle(n);
    if (cs.backgroundImage && cs.backgroundImage !== "none") return null;
    const c = rgba(cs.backgroundColor);
    if (c && c.a > 0) { stack.push(c); if (c.a === 1) break; }
  }
  return stack.reverse().reduce((under, c) => over(c, under), { r: 11, g: 13, b: 18, a: 1 });
}

export function runChecks(root) {
  const out = {};
  const fail = (id, why) => (out[id] = out[id] || []).push(why);
  const all = [...root.querySelectorAll("*")].filter(visible);

  const hd = root.querySelector(".ads-header");
  if (hd) {
    const r = hd.getBoundingClientRect();
    if (Math.round(r.height) !== 48) fail(1, `the header is ${Math.round(r.height)} px high`);
    if (hd.scrollWidth > hd.clientWidth + 1) fail(1, `the header's contents are ${hd.scrollWidth - hd.clientWidth} px too wide`);
    for (const c of hd.children) { const b = c.getBoundingClientRect(); if (visible(c) && (b.top < r.top - 1 || b.bottom > r.bottom + 1)) fail(1, `${label(c)} sits outside the row`); }
  }

  const rr = root.getBoundingClientRect();
  if (document.documentElement.scrollWidth > window.innerWidth + 1) fail(2, "the page itself scrolls sideways");
  for (const el of all) {
    const cs = getComputedStyle(el);
    // one thing is meant to scroll sideways and says so: the Cut's timeline, drawn to scale (data-sideways)
    if ((cs.overflowX === "auto" || cs.overflowX === "scroll") && el.scrollWidth > el.clientWidth + 1 && !el.hasAttribute("data-sideways")) fail(2, `${label(el)} has a sideways scroll bar`);
    if (el.classList.contains("ads-page") || el.classList.contains("ads-card") || el.classList.contains("ads-sec")) {
      const b = el.getBoundingClientRect();
      if (b.right > rr.right + 1) fail(2, `${label(el)} runs ${Math.round(b.right - rr.right)} px past the window`);
    }
  }

  const sizes = new Set();
  for (const el of all) {
    if (!ownText(el)) continue;
    const px = seenPx(parseFloat(getComputedStyle(el).fontSize), svgScale(el));
    sizes.add(px);
    if (px < 13) fail(3, `${label(el)} is ${px} px`);
    else if (!RAMP.includes(px)) fail(3, `${label(el)} is ${px} px, which is not one of the six sizes`);
  }
  if (sizes.size < 3) fail(3, `only ${sizes.size} text size${sizes.size === 1 ? "" : "s"} on this screen`);

  for (const b of root.querySelectorAll(".ads-btn")) {
    if (!visible(b)) continue;
    const a = b.getBoundingClientRect(), was = b.disabled;
    b.disabled = !was;
    const c = b.getBoundingClientRect();
    b.disabled = was;
    if (Math.abs(a.width - c.width) > 0.5 || Math.abs(a.height - c.height) > 0.5 || Math.abs(a.left - c.left) > 0.5) fail(4, `${label(b)} changes size when it is turned off`);
  }

  for (const img of root.querySelectorAll("img")) {
    const ok = [img, img.parentElement].some((n) => n && getComputedStyle(n).aspectRatio !== "auto") || (img.getAttribute("width") && img.getAttribute("height"));
    if (!ok) fail(5, `a picture in ${label(img.parentElement)} has no reserved shape`);
  }

  for (const s of root.querySelectorAll("select")) if (getComputedStyle(s).appearance !== "none") fail(6, "a select uses the browser's own look");
  for (const el of all) {
    const cs = getComputedStyle(el);
    if ((cs.overflowY === "auto" || cs.overflowY === "scroll") && cs.scrollbarWidth !== "thin") fail(6, `${label(el)} has the browser's own scroll bar`);
  }

  for (const el of root.querySelectorAll("button, a[href], input, select, textarea, [tabindex]")) {
    if (!visible(el)) continue;
    const name = el.getAttribute("aria-label") || el.getAttribute("title") || el.textContent.trim() || el.closest("label")?.textContent.trim() || el.getAttribute("placeholder");
    if (!name) fail(7, `${label(el)} has no name`);
    if (el.style.outline === "none") fail(7, `${label(el)} switches its focus ring off`);
  }
  const hasRing = [...document.styleSheets].some((sh) => { try { return [...sh.cssRules].some((r) => r.selectorText && r.selectorText.includes(":focus-visible") && /outline/.test(r.cssText)); } catch { return false; } });
  if (!hasRing) fail(7, "the style sheet has no focus ring rule");

  for (const el of all) {
    if (!ownText(el) || el.closest(":disabled") || el.closest("[data-on-picture]")) continue;
    const cs = getComputedStyle(el), fg = rgba(cs.color), bg = backdrop(el, root);
    if (!fg || !bg) continue;
    const f = over(fg, bg), a = lum(f), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    if (ratio < 4.5) fail(8, `${label(el)} is ${ratio.toFixed(1)}:1`);
  }

  root.setAttribute("data-reduce-motion", "");
  const ms = (v) => Math.max(...String(v).split(",").map((x) => (x.trim().endsWith("ms") ? parseFloat(x) : parseFloat(x) * 1000) || 0));
  for (const el of all) {
    const cs = getComputedStyle(el);
    if (ms(cs.transitionDuration) > 70) fail(9, `${label(el)} still takes ${ms(cs.transitionDuration)} ms`);
    if (cs.animationName !== "none" && ms(cs.animationDuration) > 70) fail(9, `${label(el)} still animates for ${ms(cs.animationDuration)} ms`);
  }
  root.removeAttribute("data-reduce-motion");

  // a long body must scroll between the title and the buttons, never push the buttons out of reach
  for (const a of root.querySelectorAll(".ads-dialog .actions")) {
    if (!visible(a)) continue;
    const b = a.getBoundingClientRect();
    if (b.bottom > rr.bottom + 1 || b.top < rr.top - 1 || b.right > rr.right + 1 || b.left < rr.left - 1) fail(11, `the buttons of "${a.parentElement.getAttribute("aria-label") || "a dialog"}" are outside the window`);
  }

  return Object.keys(NAMES).filter((k) => !TOUR_ONLY.includes(k)).map((k) => ({ id: Number(k), name: NAMES[k], ok: !out[k], detail: out[k] ? [...new Set(out[k])].slice(0, 4).join("; ") : "" }));
}

// wait for a redraw, then jump every entrance animation to its end, so nothing is measured mid-move
// (jumping, not waiting: a page in a hidden tab never finishes an animation by itself)
const settle = async (root) => {
  await new Promise((r) => setTimeout(r, 60));
  for (const a of root.getAnimations ? root.getAnimations({ subtree: true }) : []) { try { a.finish(); } catch { /* endless ones cannot be finished */ } }
};

// A request that is not a GET but only reads: opening the Prompter sends the built prompt to be compared with what is kept.
const READS = ["/ads/api/prompter/open", "/ads/api/shot/clip_preview", "/ads/api/prompter/passes"];  // POSTs that only read: shot/clip_preview builds the prompt on a copy and saves nothing; prompter/passes counts what a press would send and sends nothing
// A delete or the bin's Restore and Empty: all POSTs, so the tour refuses them like any other; check 10 names them apart.
const DELETES = /^\/ads\/api\/(bin\/|studio_bin\/|project\/delete)/;
// What the tour answers, itself, to any other request that is not a GET. The request never leaves the page.
const REFUSED = "Check the interface only looks. This was not sent.";
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

// One tour at a time. A second Check the interface while the first still walks gets the first one's result: a second
// walk would take the first one's refusing wrapper for the page's own fetch and put that back, for good, when it ends.
let walking = null;
export function tour(api) {
  if (!walking) walking = walk(api).finally(() => { walking = null; });
  return walking;
}

async function walk(api) {
  const S = api.S, sent = [], seenSizes = new Set();
  const real = window.fetch;
  // While the tour walks, the page can only read. A request that would save, queue or generate is written down for
  // check 10 and refused here: it is not passed on, so nothing the tour presses can start a run or save anything.
  window.fetch = (url, opts) => {
    const m = String((opts && opts.method) || (url && url.method) || "GET").toUpperCase(), path = String((url && url.url) || url).split("?")[0];
    if (m === "GET" || READS.includes(path)) return real(url, opts);
    sent.push(`${m} ${path}`);
    return Promise.resolve(new Response(JSON.stringify({ ok: false, error: REFUSED }), { status: 409, headers: { "Content-Type": "application/json" } }));
  };
  const keep = { view: S.view, tab: S.tab, sel: S.sel, drawer: S.drawer, menu: S.menu, page: S.page, insp: S.insp, name: S.name };
  const held = api.panels();  // the make panels that are open now, with what is typed in them: put back when the tour ends
  const lights = S.root.getAttribute("data-theme");
  const found = {};
  const miss = (id, why) => (found[id] = found[id] || []).push(why);
  // every screen is measured twice: on paper, and with the lights off. Only the attribute changes; the saved choice does not.
  const look = async (where) => {
    await settle(S.root);
    for (const t of ["paper", "dark"]) {
      S.root.setAttribute("data-theme", t);
      // A control that fades its colour (a choice in a row of choices) starts a fade to the other lights' colour here.
      // Measured at once it still has the old ink on the new paper, and reads as 1.6:1. Asking for the animations
      // makes the browser start those fades; each is jumped to its end, so what is measured is what stays on screen.
      for (const a of S.root.getAnimations ? S.root.getAnimations({ subtree: true }) : []) { try { a.finish(); } catch { /* endless ones cannot be finished */ } }
      for (const el of S.root.querySelectorAll("*")) if (ownText(el) && visible(el)) seenSizes.add(Math.round(parseFloat(getComputedStyle(el).fontSize)));
      for (const r of runChecks(S.root)) if (!r.ok) miss(r.id, `${where}${t === "dark" ? ", lights off" : ""}: ${r.detail}`);
    }
    S.root.setAttribute("data-theme", lights);
  };
  // The tour presses openers only. A button inside an open make panel is never pressed: the button that starts a run
  // there has the same words as the one that opens the panel (Make the still, Make the clip).
  // A delete button (warn ink, .is-danger) is never pressed, so no delete dialog is ever opened by the tour.
  const press = (re) => { const b = [...S.root.querySelectorAll("button")].find((x) => visible(x) && !x.disabled && !x.closest(".ads-make") && !x.classList.contains("is-danger") && re.test(x.textContent.trim())); if (b) b.click(); return !!b; };
  // one stop of the tour: open something that only reads, measure it, close it without saving. A stop that is not
  // there on this project (no shot, no approved place) is left out, and so is one that was open already: the tour
  // closes only what it opened. A make panel you had open on the shot or item the tour selects stays as it is. One on
  // another shot or item is taken off the page when the tour selects its own (the inspector shows one thing at a
  // time); it is held, with what you typed in it, and put back when the tour ends (`held`).
  const stop = async (where, open, close, ms = 600, then) => {
    let opened = false;
    try { opened = !!open(); if (!opened) return; await wait(ms); await look(where); if (then) await then(); }
    catch (e) { /* this stop could not be opened here */ }
    finally { if (opened) { try { close(); } catch (e) { /* already closed */ } } }
  };
  const shut = () => api.closeLayers();
  const title = (t) => () => S.root.querySelector(`[title="${t}"]`)?.click();
  const checked = { keys: false, place: false };

  // 12: a key the page underneath binds nothing to is pressed in a field and on the page; a listener where the page
  // underneath listens (the window, on the way up) must see neither. Never Ctrl+Enter itself: if the guard were
  // missing, that would queue the graph underneath.
  const keysStay = () => {
    const seen = [];
    const spy = (e) => { if (e.key === "F13") seen.push(e.target === document.body ? "on the page" : "in a field"); };
    window.addEventListener("keydown", spy);
    try {
      const box = S.root.querySelector("textarea, input");
      for (const el of [box, document.body]) if (el) el.dispatchEvent(new KeyboardEvent("keydown", { key: "F13", code: "F13", bubbles: true, cancelable: true }));
    } finally { window.removeEventListener("keydown", spy); }
    checked.keys = true;
    if (seen.length) miss(12, `a key pressed ${seen.join(" and ")} reached the page underneath`);
    // A paste is not a key event: it travels up to the document, where the page underneath listens. One with nothing
    // on it is sent from a field and from the page; a listener on the document must see neither. It is marked as
    // taken on the way down, so if the guard were missing the page underneath would still leave it alone.
    const pasted = [];
    const heard = (e) => pasted.push(e.target === document.body ? "on the page" : "in a field");
    const taken = (e) => e.preventDefault();
    window.addEventListener("paste", taken, true);
    document.addEventListener("paste", heard);
    try {
      const box = S.root.querySelector("textarea, input");
      for (const el of [box, document.body]) if (el) el.dispatchEvent(new Event("paste", { bubbles: true, cancelable: true }));
    } finally { document.removeEventListener("paste", heard); window.removeEventListener("paste", taken, true); }
    if (pasted.length) miss(12, `a paste ${pasted.join(" and ")} reached the page underneath`);
  };
  // 13: the script box keeps its own scroll when the page is drawn again (a shot row pressed beside it)
  const scriptStays = (row) => {
    const box = S.root.querySelector(".ads-script");
    const room = box ? box.scrollHeight - box.clientHeight : 0, top = Math.min(240, room);
    if (room >= 40) box.scrollTop = top;
    row.click();
    if (room < 40) return;
    const now = S.root.querySelector(".ads-script");
    checked.place = true;
    if (!now || Math.abs(now.scrollTop - top) > 2) miss(13, `the script box went from ${top} px to ${now ? Math.round(now.scrollTop) : 0} px when a shot was selected beside it`);
    if (now) now.scrollTop = 0;
  };
  // 13: closing a dialog with Esc leaves the page behind it where it was
  const workStays = () => {
    const w = S.root.querySelector(".ads-work");
    if (!w || w.scrollHeight - w.clientHeight < 40) return;
    const was = w.scrollTop, top = Math.min(240, w.scrollHeight - w.clientHeight);
    w.scrollTop = top;
    api.showKeys();
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", bubbles: true, cancelable: true }));
    if (S.root.querySelector(".ads-dialog-bg")) api.closeLayers();
    checked.place = true;
    if (Math.abs(w.scrollTop - top) > 2) miss(13, `the Board went from ${top} px to ${Math.round(w.scrollTop)} px when a dialog was closed with Esc`);
    w.scrollTop = was;
  };
  // 13: the inspector keeps its scroll when it is drawn again for the same thing
  const scrollStays = () => {
    const a = S.root.querySelector(".ads-inspector");
    if (!a || a.scrollHeight - a.clientHeight < 40) return;
    const top = Math.min(240, a.scrollHeight - a.clientHeight);
    a.scrollTop = top;
    api.renderInspector();
    const b = S.root.querySelector(".ads-inspector");
    checked.place = true;
    if (!b || Math.abs(b.scrollTop - top) > 2) miss(13, `the inspector went from ${top} px to ${b ? Math.round(b.scrollTop) : 0} px when it was drawn again`);
  };
  // 13: the field you are typing in is still the one in focus after a redraw, with what you typed
  const fieldStays = () => {
    const box = S.root.querySelector('.ads-inspector textarea[aria-label="The prompt for this run"]');
    if (!box) return;
    const was = box.value, typed = was + " and a word more";
    box.focus(); box.value = typed;  // typed, and not yet taken by the page
    api.renderInspector();
    const now = document.activeElement;
    checked.place = true;
    if (!now || now.getAttribute("aria-label") !== "The prompt for this run") miss(13, "the prompt box lost the focus when the inspector was drawn again");
    else if (now.value !== typed) miss(13, "the words typed in the prompt box were gone after the inspector was drawn again");
    const again = S.root.querySelector('.ads-inspector textarea[aria-label="The prompt for this run"]');
    if (again) { again.value = was; again.dispatchEvent(new Event("input", { bubbles: true })); again.blur(); }  // put the wording back as it was
  };
  // 13: while a dialog is open a digit is not a hotkey, and a redraw leaves the dialog where it is
  const dialogStays = () => {
    const tab = S.tab;
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "2", code: "Digit2", bubbles: true, cancelable: true }));
    api.render();
    checked.place = true;
    if (S.tab !== tab) miss(13, "a digit typed while a dialog was open changed the step");
    if (!S.root.querySelector(".ads-dialog-bg")) miss(13, "an open dialog was gone after a redraw");
    if (S.tab !== tab) api.setTab(tab);
  };

  api.pause(true);  // the run watcher posts while a run is out; it rests for the length of the tour
  try {
    if (S.view === "app") {
      for (const t of ["story", "library", "board", "cut"]) { api.setTab(t); await look(t); }
      api.setTab("story");
      keysStay();
      await stop("story, the look and the places", () => press(/^Look and places$/), shut);
      const row = S.root.querySelector(".ads-shotrow");
      if (row) { scriptStays(row); await look("story, a shot selected"); }
      await stop("the keys", () => { api.showKeys(); return true; }, shut, 80, dialogStays);
      api.setTab("board");
      const first = S.root.querySelector(".ads-card");
      if (first) { first.click(); await look("board, a shot selected"); workStays(); }
      const made = [...S.root.querySelectorAll(".ads-card")].find((c) => c.querySelector("img"));
      if (made) {
        made.click(); await look("board, a shot with a still");
        scrollStays();
        // Edit the shot, and in it Write the prompt by hand opened (step 5b): the fold only shows the words, nothing is kept
        await stop("board, edit the shot", () => press(/^Edit the shot$/), shut, 600,
          async () => { if (press(/^Write the prompt by hand$/)) { await wait(700); await look("board, edit the shot, the prompt written by hand"); } });
        await stop("board, the still panel", () => press(/^Make (the|another) still$/), title("Close the still panel"), 900);  // a dry run and a check: both only read
        await stop("board, the clip panel", () => press(/^Make (the clip|another take)$/), title("Close the clip panel"), 900);
        await stop("board, blocking", () => press(/^Blocking/), shut);
      }
      // Weather and light, on the first shot with a clip (a shot made from references has no still, so it is looked for by its takes): the card and
      // its frame only read. Each mode it shows is seen in turn; seeing a mode turns nothing on and sends nothing.
      const clipped = Object.values(S.data.project.shots || {}).find((sh) => (sh.takes || []).some((t) => /\.(mp4|webm|mov|mkv)$/i.test(t.file || "")));
      if (clipped) {
        api.select("shot", clipped.id); await wait(80);
        await stop("board, weather and light", () => press(/^Weather and light$/), shut, 1200, async () => {
          const modes = () => [...S.root.querySelectorAll(".ads-rain .modes button:not([disabled])")];
          for (const word of modes().map((b) => b.getAttribute("data-mode"))) {
            const b = modes().find((x) => x.getAttribute("data-mode") === word);
            if (!b || b.getAttribute("aria-pressed") === "true") continue;
            b.click(); await wait(120); await look(`board, weather and light, ${(b.firstChild?.textContent || word).toLowerCase()}`);
          }
        });
      }
      if (api.review) {
        api.review(""); await look("review mode");
        // step 8: Look for and the scene's score sheet folded out. Opening them only reads (D4 is a GET); the tour closes
        // only the folds it opened.
        const folds = () => [...S.root.querySelectorAll(".ads-review .craft button[aria-expanded]")];
        const opened = folds().filter((b) => b.getAttribute("aria-expanded") === "false").map((b) => b.textContent.trim());
        for (const label of opened) { folds().find((b) => b.textContent.trim() === label)?.click(); await wait(80); }
        if (opened.length) {
          await wait(700); await look("review mode, Look for and the score sheet open");
          for (const label of opened) folds().find((b) => b.textContent.trim() === label && b.getAttribute("aria-expanded") === "true")?.click();
        }
        api.review(null);
      }
      api.setTab("library");
      const item = S.root.querySelector(".ads-card");
      if (item) { item.click(); await look("library, a picture selected"); }
      // opening the make panel only reads: a dry run. A panel that is open already is left alone.
      const make = S.root.querySelector('.ads-make [title="Close the make panel"]') ? null : S.root.querySelector(".ads-make .ads-btn");
      if (make) { make.click(); await wait(700); await look("library, make panel open"); try { fieldStays(); } catch (e) { /* no prompt box on this card */ } S.root.querySelector('.ads-make [title="Close the make panel"]')?.click(); }
      // The Prompter's drawer opens on Library pictures only since step 5b: on a picture's make panel (its opener runs a dry
      // run only; the panel's own Make button, with the same words, is never pressed). It only reads until Refine or Accept.
      const pic = Object.values(S.data.project.library || {}).find((x) => x.kind !== "voice" && !x.turnaround && (x.versions || []).some((v) => v.file));
      if (pic) {
        api.select("item", pic.id); await wait(80);
        const opener = S.root.querySelector('.ads-make [title="Close the make panel"]') ? null
          : [...S.root.querySelectorAll(".ads-make button")].find((x) => visible(x) && !x.disabled && /^Make (this|another) picture$/.test(x.textContent.trim()));
        if (opener) { opener.click(); await wait(900); }
        const drawer = [...S.root.querySelectorAll(".ads-make button")].find((x) => visible(x) && !x.disabled && /^Prompter$/.test(x.textContent.trim()));
        if (drawer) await stop("library, the Prompter", () => { drawer.click(); return true; }, () => api.closePrompter(), 900);
        if (opener) S.root.querySelector('.ads-make [title="Close the make panel"]')?.click();
      }
      const withPic = [...S.root.querySelectorAll(".ads-card")].find((c) => c.querySelector("img"));
      if (withPic) { withPic.click(); await look("library, a picture with versions"); }
      await stop("library, sizes", () => press(/^Sizes/), shut);
      const place = Object.values(S.data.project.library || {}).find((it) => it.kind === "place" && it.approved != null && !it.base);
      if (place) { api.select("item", place.id); await stop("library, turn the camera", () => press(/^Turn the camera$/), shut, 900); }  // a dry run
      api.toggle("drawer", true); await look("run list open"); api.toggle("drawer", false);
      api.toggle("menu", true); await look("menu open"); api.toggle("menu", false);
      if (api.openBin) await stop("the film's bin", () => { api.openBin(); return true; }, () => { S.page = null; api.render(); }, 700);  // a GET only
    }
    S.page = "sheet"; api.render(); await look("component sheet"); S.page = null;
    const back = S.view === "app" ? S.name : null;
    // notes with a button go when a project is left; the tour comes back to the same project, so they are put back
    const notes = back ? [...S.root.querySelectorAll(".ads-toast[data-project]")] : [];
    await api.go("projects"); await look("projects");
    if (api.openBin) await stop("the Studio's bin", () => { api.openBin(); return true; }, () => { S.page = null; api.render(); }, 700);  // a GET only
    if (!checked.keys) keysStay();
    if (back) await api.openProject(back);
    // ...but not one that opening the project has just raised again in the same words (the note about an older plan)
    const box = S.root.querySelector(".ads-toasts"), words = (t) => t.querySelector(".grow")?.textContent || "";
    if (box && back && S.view === "app" && S.name === back) { const said = new Set([...box.children].map(words)); box.append(...notes.filter((t) => !said.has(words(t)))); }
  } finally {
    window.fetch = real;
    S.root.setAttribute("data-theme", lights);
    Object.assign(S, { tab: keep.tab, sel: keep.sel, drawer: keep.drawer, menu: false, page: null, insp: keep.insp });
    api.panels(held);  // before the page is drawn again: the inspector then finds its own shot or item, and its panel
    api.pause(false);
    api.closeLayers();
  }
  const rows = Object.keys(NAMES).filter((k) => !TOUR_ONLY.includes(k)).map((k) => ({ id: Number(k), name: NAMES[k], ok: !found[k], detail: found[k] ? found[k].slice(0, 3).join(" | ") : "" }));
  const ramp = RAMP.filter((s) => seenSizes.has(s));
  if (ramp.length < 5) { const r = rows.find((x) => x.id === 3); r.ok = false; r.detail = `only ${ramp.length} of the six sizes are used across the app` + (r.detail ? " | " + r.detail : ""); }
  const deletes = sent.filter((x) => DELETES.test(x.split(" ")[1] || ""));
  if (S.root.querySelector(".ads-dialog-bg .is-danger")) deletes.push("a delete dialog was left open");
  rows.push({ id: 10, name: NAMES[10], ok: !sent.length && !deletes.length, detail: (deletes.length ? "a delete was sent: " + deletes.slice(0, 2).join("; ") + " | " : "") + sent.slice(0, 3).join("; ") });
  rows.push({ id: 12, name: NAMES[12], ok: !found[12], detail: found[12] ? found[12].join(" | ") : "" });
  rows.push({ id: 13, name: NAMES[13], ok: !found[13], detail: found[13] ? found[13].slice(0, 3).join(" | ") : checked.place ? "" : "Not looked at here: it needs a project with a shot that has a still." });
  return rows.sort((a, b) => a.id - b.id);
}
