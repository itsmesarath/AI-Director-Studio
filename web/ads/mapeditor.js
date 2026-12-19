// AI Director Studio: the map editor, drawn over a take's frames. Shapes are placed on the first frame (a moving thing on the frame where
// it shows), the map follows the camera when the slider moves, and the view zooms and pans. It edits only the map it is given and sends
// nothing: the card that opens it (Add rain) saves the map, previews and runs. Taken out of rain.js with no change in what it does.
import { h, btn } from "./ui.js";
import { select } from "./library.js";
import { kindOf, MATERIALS, hasMaterial, setMaterial, BODIES, setBody, waterBodies, bodyWords, newShape, movePoint, removePoint, insertPoint, edgeReach,
  removeShape, setKind, carried, pathOf, canEdit, shownOn, onScreen, cardView, fitView, sameView, zoomAt, zoomBy, zoomButtons, zoomWords, viewBoxOf, viewOn,
  labelAt, toMap, pressStart, pressMove, pressEnd, wheelDoes, viewKey, keyDoes, canPlace, loadingWords, notShownWords, AGAIN_WORDS, sharpWords, drawAllowed,
  frameWanted, frameKey, takesPicture, canDo } from "./rain_logic.js";

const SVG = "http://www.w3.org/2000/svg";
export const svg = (tag, attrs) => { const el = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(attrs)) if (v != null) el.setAttribute(k, v); return el; };

// One picture: one SVG drawn over the whole frame, one image in it that stays, and a group for the map, the only part that is drawn again.
// Both are stretched to the frame ("none"), so what is drawn and what is pressed use the same sum, whatever the frame's border takes off.
export const picture = (cls, label) => {
  const image = svg("image", { x: 0, y: 0, preserveAspectRatio: "none" }), marks = svg("g", {});
  const over = svg("svg", { class: "over", "aria-hidden": "true", focusable: "false", preserveAspectRatio: "none" });
  over.append(image, marks);
  return { image, marks, over, got: null, box: h("div", { cls, tabindex: "0", role: "group", "aria-label": label, "data-on-picture": "" }, over) };
};
// A picture as this browser's own copy, read and decoded before it is shown. Its first answer says what went wrong: nothing is asked twice.
export const fetchPicture = async (url) => {
  let r;
  try { r = await fetch(url); } catch { throw new Error("The Studio did not answer, so the picture could not be read."); }
  if (!r.ok) { const j = await r.json().catch(() => null); throw new Error((j && j.error) || `The server answered ${r.status}`); }
  const im = new Image(), got = { url: URL.createObjectURL(await r.blob()), im };
  im.src = got.url;
  try { await im.decode(); } catch { URL.revokeObjectURL(got.url); throw new Error("That picture could not be read."); }
  return got;
};
export const free = (got) => { if (got) URL.revokeObjectURL(got.url); };
// The zoom row, for the map and the preview. onpress("in" | "out" | "fit"); paint(view, before): before() runs when a button in focus is about to turn off.
export const zoomRow = (onpress = () => {}) => {
  const b = { out: btn("", { icon: "minus", title: "Zoom out", onclick: () => onpress("out") }), in: btn("", { icon: "plus", title: "Zoom in", onclick: () => onpress("in") }),
    fit: btn("Fit", { title: "Show the whole picture", onclick: () => onpress("fit") }) };
  const pct = h("span", { cls: "pct t-meta t-mono" }), said = h("span", { cls: "said", role: "status" });
  return { el: h("div", { cls: "zoom", role: "group", "aria-label": "Zoom" }, b.out, pct, b.in, b.fit, said), said,
    paint(v, before = () => {}) {
      const on = zoomButtons(v);
      if (Object.keys(b).some((k) => !on[k] && document.activeElement === b[k])) before();
      for (const k of Object.keys(b)) b[k].disabled = !on[k];
      pct.textContent = zoomWords(v);
    } };
};

// The editor. `live` is read each time it is needed, never copied: its map, card, job, camera and takeN are the opener's own, and change
// under the editor (a save gives back the server's copy of the map, a look at the gate brings the card's cut).
//   live.kinds          the kinds a shape can be: [{ id, word, help, dash }]
//   live.frameUrl(w)    the address of frame w.frame, small or sharp (w.full)
//   live.also           other pictures that share the view, the zoom and the panning, and are never edited (the preview)
//   live.gone()         the card has closed
//   live.say(t, bad)    the card's line; live.said() what it says now
//   live.paintGo()      the card's buttons and words, after anything that may change them
//   live.onChange()     the map changed (its shapes, its points or what the camera is measured on)
//   live.onRefused()    a frame was refused: awaited before the editor asks again
// Returns the pieces the card lays out, and what it may call.
export function mapEditor(live) {
  const { kinds, frameUrl, also = [], gone, say, said, paintGo, onChange, onRefused } = live;
  const pic = picture("frame", "The frame"), pics = [pic, ...also];
  let view = fitView(), showing = null, pending = [], refused = [], settle = null, telling = null, spin = null, held = null, lost = null;
  let sel = null, drawing = null, f = 0, press = null, last = null, refining = false, scrub = null, count = null;
  const focusOn = (p) => p.box.focus({ preventScroll: true });
  const row = zoomRow((k) => setView(k === "fit" ? fitView() : zoomBy(live.map, view, k === "in" ? 1 : -1)));
  const setView = (v) => {
    const told = zoomWords(v) !== zoomWords(view);
    view = v;
    row.paint(v, () => focusOn(pic));
    for (const p of pics) p.over.setAttribute("viewBox", viewBoxOf(live.map, v));
    if (told) { clearTimeout(telling); telling = setTimeout(() => { row.said.textContent = `Zoom ${zoomWords(view)}`; }, 500); }   // said once, when the zooming has ended
    paint();
    ask();
  };

  // ---- which picture of the frame. The small one first, then the sharp one once the slider and the zoom have rested
  const sharp = h("p", { cls: "t-meta", "data-part": "sharp" });
  const needs = () => (live.card && live.map && !gone() ? frameWanted({ f, showing, card: live.card, shownWidth: pic.over.clientWidth, zoom: view.z, dpr: window.devicePixelRatio || 1, pending, refused }) : null);
  const ask = () => { clearTimeout(settle); const w = needs(); if (w) settle = setTimeout(loadFrame, w.full ? 500 : 160); };
  const loadFrame = async () => {
    const w = needs();
    if (!w) return;
    let got = null, error = "";
    pending.push(w);
    try { got = await fetchPicture(frameUrl(w)); }
    catch (e) { error = e.message; refused.push(frameKey(w.frame, w.full)); await onRefused(); }   // a render that holds this frame: the card waits for its end, and then asks again
    pending = pending.filter((x) => x !== w);
    if (gone()) return free(got);
    if (got && takesPicture(w, f, showing)) {
      const was = pic.got;
      pic.got = got;
      pic.image.setAttribute("href", got.url);
      showing = { frame: w.frame, full: w.full || w.frame === 0 };
      sharp.textContent = "";
      free(was);
      if (lost && lost.frame === w.frame) { if (said().startsWith(lost.words)) say(""); lost = null; }   // it shows now
    } else if (got) free(got);
    else if (w.frame === f && w.full) sharp.textContent = sharpWords(f, error);   // the frame, the slider, the small picture, the view and the map stay
    else if (w.frame === f) {   // there is no picture of it at all: back to the one on screen, when there is one
      lost = { frame: f, words: notShownWords(f, error) };
      if (showing) setFrame(showing.frame, false);
      say(lost.words, true);
    }
    ask();
  };
  // The frame he is on was refused and nothing shows it: his press asks for it once more. -> why it could not be shown, or ""
  const askAgain = () => {
    const key = frameKey(f, false);
    if (!lost || lost.frame !== f || canPlace(f, showing) || !refused.includes(key)) return "";
    refused = refused.filter((k) => k !== key);
    ask();
    return lost.words;
  };
  // chosen: the owner's own choice, after which a refused frame may be asked for once more
  const setFrame = (k, chosen = true) => { f = k; if (chosen) refused = []; sharp.textContent = ""; if (scrub) { scrub.value = k; count.textContent = `Frame ${k}`; } ask(); paint(); paintGo(); };
  const cutNote = h("p", { cls: "t-meta", "data-part": "cut", style: { color: "var(--warn)" } });  // past a cut: another shot, with no map on it
  const wide = new Map();   // a name's width over its size, measured once each
  const widthOf = (t, font) => {
    const k = t.textContent;
    if (!wide.has(k)) { const w = t.getComputedTextLength ? t.getComputedTextLength() / font : 0; if (!w) return k.length * 0.62 * font; wide.set(k, w); }
    return wide.get(k) * font;
  };
  const paint = () => {
    const map = live.map;
    pic.marks.replaceChildren();
    const v = cardView(live.card, live.job, "", true, f);
    cutNote.textContent = v.cutNote;
    pic.box.setAttribute("aria-label", `Frame ${f} of take ${live.takeN}${v.map ? ", with the map" : ""}`);
    if (!v.map) return;
    const size = onScreen(map.width, pic.over.clientWidth, view.z);  // labels and handles keep their size on screen, whatever the take's size and the zoom
    const handles = [];   // last, on top of every shape: one further down the list would take the presses meant for them
    for (const s of map.shapes) {
      if (!shownOn(s, f)) continue;
      const moving = s.kind === "moving", path = !moving && f ? pathOf(live.camera, s.id) : null, pts = s.points.map((q2) => carried(path, f, q2)), on = sel === s.id, k = kindOf(s.kind);
      const line = pts.map((x) => x.map((n) => n.toFixed(2)).join(",")).join(" ");
      pic.marks.append(svg("polygon", { points: line, class: "under" }), svg("polygon", { points: line, class: on ? "shape on" : "shape", "stroke-dasharray": k.dash || null, "data-id": s.id }));
      const t = svg("text", { class: "tag", style: `font-size:${size.font}px;stroke-width:${size.stroke}px` });
      t.textContent = s.label;
      pic.marks.append(t);
      const at = labelAt(map, view, pts, size, widthOf(t, size.font));
      if (at) { t.setAttribute("x", at[0]); t.setAttribute("y", at[1]); } else t.remove();
      if (on && canEdit(s, f)) pts.forEach((p, i) => handles.push(svg("circle", { cx: p[0], cy: p[1], r: size.handle, class: "ring" }), svg("circle", { cx: p[0], cy: p[1], r: size.handle, class: "point", "data-i": i })));
    }
    pic.marks.append(...handles);
  };
  const selected = () => live.map.shapes.find((x) => x.id === sel) || null;
  const pressed = (a) => {   // what a press on the map came to, when it ended
    const s = selected(), failed = askAgain(), no = drawAllowed(live.card, f);
    if (a.do === "moved") return changed();
    if (a.do === "restore") { if (s) s.points[a.i] = a.to; onChange(); paint(); return paintGo(); }
    if (a.do === "remove") { removePoint(s, a.i); return changed(); }
    if (a.do === "select") { sel = a.id; drawing = null; drawList(); paint(); return paintGo(); }
    if (a.do === "add") { if (!insertPoint(live.map, s, ...a.at, refining ? edgeReach(live.map.width, pic.over.clientWidth, view.z) : 0)) say("A shape holds at most 64 points."); return changed(); }
    if (a.do === "loading" && !no.ok) return say(no.words, true);
    if (failed && (a.do === "loading" || a.do === "none")) return say(failed + AGAIN_WORDS, true);
    if (a.do === "loading") return say(loadingWords(f));
    if (a.do === "wrong_frame") return say(s.kind === "moving" ? `${s.label} is drawn on frame ${s.at_f || 0}. Go to that frame to change it.` : "The map is drawn on the first frame. Go back to frame 0 to change it.");
    if (a.do === "none") say(s ? "Press Edit points in the list to add to a shape, or drag one of its points." : "Add a shape first, then click on the frame to place its points.");
  };
  // The same presses and keys on every picture; only the map's are ever for a point. Nothing listens outside the picture itself.
  for (const p of pics) {
    const { over, box } = p, edits = p === pic;
    const ev = (e) => ({ id: e.pointerId, button: e.button, buttons: e.buttons, primary: e.isPrimary, x: e.clientX, y: e.clientY, t: e.timeStamp });
    const end = (cancelled) => {
      const a = pressEnd(press, { cancelled, selected: selected(), drawing, last, f });
      press = null;
      last = a.last;
      over.classList.remove("is-panning");
      if (edits) pressed(a);
    };
    const mine = (e) => press && press.over === over && press.id === e.pointerId;
    over.addEventListener("mousedown", (e) => e.preventDefault());   // no scrolling by the middle button, and the focus goes where the press puts it
    over.addEventListener("pointerdown", (e) => {
      const map = live.map, s = selected(), hit = edits && s ? e.target.closest?.("[data-i]") : null, other = edits ? e.target.closest?.("[data-id]") : null, i = hit ? Number(hit.dataset.i) : null;
      const at = toMap(map, view, over.getBoundingClientRect(), e.clientX, e.clientY), from = hit ? s.points[i] : null;
      const begin = () => pressStart(ev(e), { busy: !!press, point: i, from, other: other ? other.dataset.id : null, at, view, ready: canPlace(f, showing) && drawAllowed(live.card, f).ok });
      if (!begin()) return;
      focusOn(p);   // first: a box that loses the focus may change the frame (the frame a moving thing is drawn on)
      press = { ...begin(), over };
      try { over.setPointerCapture(e.pointerId); } catch { /* the pointer is gone already: the next move or press ends it */ }
    });
    over.addEventListener("pointermove", (e) => {
      if (!mine(e)) return;
      const r = pressMove(press, ev(e), live.map, over.getBoundingClientRect());
      if (r.do === "release" || r.do === "cancel") return end(r.do === "cancel");
      press = r.press;
      over.classList.toggle("is-panning", press.kind === "pan");
      if (r.do === "pan" && !sameView(r.view, view)) setView(r.view);
      if (r.do === "drag" && selected()) { movePoint(live.map, selected(), press.point, ...r.at); paint(); }
    });
    over.addEventListener("pointerup", (e) => { if (mine(e)) end(false); });
    for (const t of ["pointercancel", "lostpointercapture"]) over.addEventListener(t, (e) => { if (mine(e)) end(true); });
    box.addEventListener("keydown", (e) => {
      if (press) { if (viewKey(e)) e.preventDefault(); return; }   // the view keeps still while a button is down
      const r = keyDoes(live.map, view, e, held);
      held = r.held;
      if (r.prevent) e.preventDefault();
      if (!sameView(r.view, view)) setView(r.view);
    });
  }
  // The wheel is heard on the whole left column, so a spin that began beside a picture is still that spin when a picture comes under it.
  const left = h("div", { cls: "left" });
  left.addEventListener("wheel", (e) => {
    if (press) { if (e.cancelable) e.preventDefault(); return; }
    const p = pics.find((x) => x.box.contains(e.target));
    const r = wheelDoes(spin, { deltaY: e.deltaY, deltaMode: e.deltaMode, ctrlKey: e.ctrlKey, cancelable: e.cancelable, timeStamp: e.timeStamp, over: !!p }, !!p && document.activeElement === p.box, view);
    spin = r.gesture;
    if (r.prevent) e.preventDefault();
    if (r.z != null && r.z !== view.z) setView(zoomAt(live.map, view, r.z, toMap(live.map, view, p.over.getBoundingClientRect(), e.clientX, e.clientY)));
  }, { passive: false });

  // ---- the list of shapes
  const list = h("div", { cls: "shapes", role: "group", "aria-label": "Shapes on the map" });
  const editShape = (s) => {
    sel = s.id; drawing = s.id; refining = s.points.length >= 3;
    const at = s.kind === "moving" ? s.at_f || 0 : 0, no = drawAllowed(live.card, at);
    if (f !== at) setFrame(at);
    askAgain(); drawList(); setView(viewOn(live.map, view, s.points)); paintGo(); focusOn(pic);
    say(no.ok ? `Click on the frame to add points to ${s.label}. Press Done when it is right.` : no.words, !no.ok);
  };
  const addSel = { kind: "ground" };
  const addShape = () => {
    const moving = addSel.kind === "moving", no = drawAllowed(live.card, f);
    if (moving && !no.ok) return say(no.words, true);
    if (!moving && f) setFrame(0);
    const s = newShape(live.map, addSel.kind, moving ? f : 0);
    if (!s) return;
    sel = s.id; drawing = s.id; refining = false;
    askAgain(); changed(); focusOn(pic);
    say(moving ? `Click on frame ${f} to place its points. Press Done when it is right.` : "Click on the frame to place its points. Press Done when it is right.");
  };
  const setKindOf = (s, v) => {   // a shape with no points yet becomes a Moving one on the frame on screen, or on frame 0 past a cut
    const no = v === "moving" && !s.points.length ? drawAllowed(live.card, f) : { ok: true };
    setKind(s, v, s.points.length || !no.ok ? 0 : f);
    changed();
    if (!no.ok) say(no.words, true);
  };
  const setAt = (s, box) => {   // the frame a moving thing is drawn on: never one of another shot
    const at = Math.max(0, Math.min(live.card.frames - 1, Math.round(Number(box.value) || 0))), no = drawAllowed(live.card, at);
    if (!no.ok) { box.value = s.at_f || 0; return say(no.words, true); }
    s.at_f = at;
    setFrame(at);
    changed();
  };
  const drawList = () => {
    const map = live.map, card = live.card, read = canDo(card, "body") ? waterBodies(map) : {};
    list.replaceChildren(...map.shapes.map((s) => {
      const label = h("input", { value: s.label, maxlength: 40, "aria-label": `Name of shape ${s.id}`, oninput: (e) => { s.label = e.target.value; paint(); paintGo(); } });
      return h("div", { cls: "row" + (sel === s.id ? " is-on" : "") },
        h("button", { type: "button", cls: "pick t-meta", "aria-pressed": String(drawing === s.id), title: "Edit points: clicks on the frame add to this shape", onclick: () => (drawing === s.id ? finish() : editShape(s)) }, drawing === s.id ? "Done" : `${s.points.length} pts`),
        label,
        select(null, kinds.map((k) => [k.id, k.word]), s.kind, (v) => setKindOf(s, v), `Kind of ${s.label}`),
        hasMaterial(s.kind) ? select(null, MATERIALS.map((m) => [m.id, m.word]), s.material || "", (v) => { setMaterial(s, v); changed(); }, `What ${s.label} is made of`) : null,
        read[s.id] ? select(null, BODIES.map((b) => [b.id, b.word]), s.body || "", (v) => { setBody(s, v); changed(); }, `Pond or puddle for ${s.label}`) : null,
        s.kind !== "moving" ? h("label", { cls: "ads-tick cam", title: "Measure the camera on this: something solid that does not move" }, h("input", { type: "checkbox", checked: !!s.anchor, "aria-label": `Measure the camera on ${s.label}`, onchange: (e) => { if (e.target.checked) s.anchor = true; else delete s.anchor; onChange(); paintGo(); } }), h("span", { cls: "t-meta" }, "Camera")) : null,
        s.kind === "moving" ? h("input", { type: "number", min: 0, max: card.frames - 1, step: 1, value: s.at_f || 0, "aria-label": `Frame ${s.label} is drawn on`, title: "The frame it is drawn on. Its points belong to this frame.", onchange: (e) => setAt(s, e.target) }) : null,
        btn("", { quiet: true, icon: "x", title: `Take ${s.label} off the map`, onclick: () => { removeShape(live.map, s.id); if (sel === s.id) sel = null; if (drawing === s.id) drawing = null; changed(); } }),
        bodyWords(read[s.id]) ? h("p", { cls: "t-meta read" }, bodyWords(read[s.id])) : null);
    }));
  };
  const finish = () => { drawing = null; drawList(); paint(); say(""); };
  const note = h("p", { cls: "t-meta", style: { color: "var(--warn)" } });
  const changed = () => { note.replaceChildren(); onChange(); drawList(); paint(); paintGo(); };
  const kindHelp = h("div", { cls: "kinds" }, kinds.map((k) => h("p", { cls: "t-meta" }, h("span", { cls: "tape t-meta" }, k.word), ` ${k.help}`)));

  return {
    pic, left, list, note, kindHelp, cutNote,
    get frame() { return f; },
    get sel() { return sel; }, set sel(v) { sel = v; },
    set drawing(v) { drawing = v; },
    // Once the card is read: every picture takes the take's shape, and the frame slider is made.
    start() {
      const map = live.map;
      for (const p of pics) {
        p.box.style.aspectRatio = `${map.width} / ${map.height}`;
        p.image.setAttribute("width", map.width); p.image.setAttribute("height", map.height);
      }
      scrub = h("input", { type: "range", min: 0, max: live.card.frames - 1, step: 1, value: 0, "aria-label": "Frame to look at", oninput: (e) => setFrame(Number(e.target.value)) });
      count = h("span", { cls: "t-meta t-mono" }, "Frame 0");
    },
    // The left column: the zoom row, the frame with the map, the slider, and then what the card puts under it.
    layout(...after) {
      left.append(row.el, h("p", { cls: "t-meta" }, "Click the picture, then use the wheel, + and -. Drag to move it. Press 0 to fit."),
        pic.box, h("div", { cls: "scrub" }, scrub, count), cutNote, sharp, ...after);
    },
    // The kind of the next shape, and the button that adds it.
    adders: () => [select(null, kinds.map((k) => [k.id, k.word]), addSel.kind, (v) => { addSel.kind = v; }, "Kind of the new shape"),
      btn("Add a shape", { icon: "plus", onclick: addShape })],
    paint, ask, loadFrame, setFrame, setView, drawList, changed,
    // the gate changed: a refused frame may be asked for again
    retry() { refused = []; sharp.textContent = ""; ask(); },
    tidy() { for (const t of [settle, telling]) clearTimeout(t); free(pic.got); pic.got = null; },
  };
}
