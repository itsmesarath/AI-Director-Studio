// Story board: scenes as lanes, shots as cards, cuts as arrows, plus the filmstrip.
// Plain DOM + SVG. Edits only change the project in memory and mark it unsaved; nothing is queued from here.
import { computeLayout, fitView, zoomAt, clampZoom, dropIndex, reorder, neighbour, filmSegments, snapLength, colsFor, orderedShots, CARD } from "./layout.js";
import { shotChips } from "./outline.js";
import { iconEl } from "./icons.js";

const viewKey = (name) => `csx.board.${name || "none"}`;
function loadView(name) { try { return JSON.parse(localStorage.getItem(viewKey(name)) || "null"); } catch { return null; } }
function saveView(name, v) { try { localStorage.setItem(viewKey(name), JSON.stringify(v)); } catch { /* storage full or blocked */ } }

export function fnInfo(vocab, value) {
  return (vocab?.functions || []).find((f) => f.value === value) || null;
}
function label(list, value) { const x = (list || []).find((o) => o.value === value); return x ? x.label : ""; }

export function renderBoard(container, ctx) {
  const { h, S, vocab } = ctx;
  const p = S.p;
  const wrap = h("div", { cls: "csx-board-wrap", tabIndex: 0, role: "application", "aria-label": "Story board. Arrow keys move between shots, Enter opens a shot, plus and minus zoom, 0 fits." });
  const board = h("div", { cls: "csx-board" });
  const zoomTxt = h("span", {}, "100%");
  wrap.append(board);
  container.append(wrap);

  const cols = colsFor(Math.max(640, (container.clientWidth || 1200) - 8));
  const lay = computeLayout(p.shots, p.scenes, { cols });
  const byId = new Map(p.shots.map((s) => [s.id, s]));
  let view = loadView(S.name);
  const fit = () => fitView(lay, wrap.clientWidth || 1200, wrap.clientHeight || 600);
  const apply = () => { board.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.zoom})`; zoomTxt.textContent = Math.round(view.zoom * 100) + "%"; };
  const setView = (v) => { view = v; apply(); saveView(S.name, view); };

  board.style.width = lay.width + "px";
  board.style.height = lay.height + "px";

  // lanes
  for (const ln of lay.lanes) {
    board.append(h("div", { cls: "csx-lane-bg", style: { left: ln.x + "px", top: ln.y + "px", width: ln.w + "px", height: ln.h + "px" } }));
    board.append(h("div", { cls: "csx-lane-label", style: { left: ln.x + 16 + "px", top: ln.y + 10 + "px" } },
      `Scene ${ln.scene}${ln.title ? ": " + ln.title : ""}`, h("span", {}, `${ln.count} ${ln.count === 1 ? "shot" : "shots"} · ${ln.total_s} s`)));
  }

  // arrows
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "csx-arrows"); svg.setAttribute("width", lay.width); svg.setAttribute("height", lay.height);
  const defs = document.createElementNS(NS, "defs");
  defs.innerHTML = '<marker id="csx-head" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="rgba(233,237,243,.35)" stroke="none"/></marker>';
  svg.append(defs);
  for (const a of lay.arrows) {
    const g = document.createElementNS(NS, "g");
    if (a.hold) g.setAttribute("class", "csx-arrow-hold");
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", a.path); path.setAttribute("marker-end", "url(#csx-head)");
    g.append(path); svg.append(g);
  }
  board.append(svg);
  for (const a of lay.arrows) {
    const btn = h("button", { cls: "csx-cutlabel", style: { left: a.lx + "px", top: a.ly + "px" }, title: `Cut from ${a.from} to ${a.to}. Click to change.`,
      onpointerdown: (e) => e.stopPropagation(),
      onclick: (e) => {
        e.stopPropagation();
        const s = byId.get(a.from);
        ctx.menu((vocab?.cuts || ["cut"]).map((c) => [c, () => { s.cut = c; ctx.dirty(); ctx.render(); }, c === (s.cut || "cut")]), e.clientX, e.clientY);
      } }, shortCut(a.cut));
    board.append(btn);
  }

  // cards
  const cardEls = new Map();
  for (const k of lay.cards) {
    const s = byId.get(k.id);
    const f = fnInfo(vocab, s.function);
    const li = ctx.lints[s.id];
    const thumb = h("div", { cls: "csx-shot-thumb" },
      s.start_frame ? h("img", { src: ctx.fileSrc(s.start_frame, 320), alt: "", loading: "lazy", draggable: false })
        : h("div", { cls: "csx-noframe" }, iconEl("image", 22), "No start frame yet"),
      li && li.count ? h("span", { cls: "csx-lintdot " + (li.worst === "fail" ? "csx-fail" : "csx-warn"), title: li.items.filter((i) => i.severity !== "info").map((i) => i.message).join("\n") }, iconEl("triangle-alert", 13), String(li.count)) : null);
    const size = label(vocab?.sizes, s.size), move = label(vocab?.moves, s.move);
    const el = h("div", { cls: "csx-shot" + (S.sel.shot === s.id ? " csx-sel" : ""), "data-id": s.id, role: "button", "aria-label": `${s.id} ${s.title || ""}`,
      style: { left: k.x + "px", top: k.y + "px", width: k.w + "px", height: k.h + "px" } },
      h("div", { cls: "csx-shot-stripe", style: { background: f ? f.colour : "rgba(233,237,243,.12)" } }),
      thumb,
      h("div", { cls: "csx-shot-body" },
        h("div", { cls: "csx-shot-top" }, f ? h("span", { cls: "csx-badge", style: { background: f.colour }, title: `${f.label}: ${f.question}` }, f.badge) : null,
          h("span", { cls: "csx-shot-id" }, s.id), h("span", { cls: "csx-shot-len" }, `${fmtLen(s.length_s)} s`)),
        h("div", { cls: "csx-shot-title" }, s.title || firstWords(s.action) || "Untitled shot"),
        h("div", { cls: "csx-shot-meta" }, size ? h("span", { cls: "csx-chip" }, size) : null, move && s.move !== "static" ? h("span", { cls: "csx-chip" }, move) : (s.move === "static" ? h("span", { cls: "csx-chip" }, "Still") : null), shotChips(ctx, s, { camera: false, lens: false }))));
    cardEls.set(s.id, el);
    board.append(el);
    attachCardDrag(el, s, k);
  }

  function attachCardDrag(el, s, k) {
    el.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      e.stopPropagation();
      const sx = e.clientX, sy = e.clientY;
      let dragging = false;
      el.setPointerCapture(e.pointerId);
      const move = (ev) => {
        const dx = (ev.clientX - sx) / view.zoom, dy = (ev.clientY - sy) / view.zoom;
        if (!dragging && Math.hypot(dx, dy) > 6) { dragging = true; el.classList.add("csx-dragging"); }
        if (dragging) { el.style.left = k.x + dx + "px"; el.style.top = k.y + dy + "px"; }
      };
      const up = (ev) => {
        el.removeEventListener("pointermove", move); el.removeEventListener("pointerup", up); el.removeEventListener("pointercancel", up);
        if (!dragging) { ctx.select(s.id, true); return; }
        const dx = (ev.clientX - sx) / view.zoom, dy = (ev.clientY - sy) / view.zoom;
        const to = dropIndex(lay, s.id, k.x + dx + k.w / 2, k.y + dy + k.h / 2);
        const ch = reorder(p.shots, s.id, to);
        if (ch.length) { for (const c of ch) byId.get(c.id).order = c.order; ctx.dirty(); }
        ctx.render();
      };
      el.addEventListener("pointermove", move); el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
    });
  }

  // pan + zoom
  wrap.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.button !== 1) return;
    const sx = e.clientX, sy = e.clientY, ox = view.x, oy = view.y;
    wrap.classList.add("csx-panning"); wrap.setPointerCapture(e.pointerId);
    const move = (ev) => { view = { ...view, x: ox + ev.clientX - sx, y: oy + ev.clientY - sy }; apply(); };
    const up = () => { wrap.classList.remove("csx-panning"); wrap.removeEventListener("pointermove", move); wrap.removeEventListener("pointerup", up); saveView(S.name, view); };
    wrap.addEventListener("pointermove", move); wrap.addEventListener("pointerup", up);
  });
  wrap.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = wrap.getBoundingClientRect();
    setView(zoomAt(view, e.deltaY < 0 ? 1.1 : 1 / 1.1, e.clientX - r.left, e.clientY - r.top));
  }, { passive: false });
  const zoomBy = (f) => setView(zoomAt(view, f, (wrap.clientWidth || 0) / 2, (wrap.clientHeight || 0) / 2));
  wrap.addEventListener("keydown", (e) => {
    const dirs = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" };
    if (dirs[e.key]) { e.preventDefault(); const id = neighbour(lay, S.sel.shot, dirs[e.key]); if (id) ctx.select(id, false); return; }
    if (e.key === "Enter" && S.sel.shot) { e.preventDefault(); ctx.select(S.sel.shot, true); return; }
    if (e.key === "+" || e.key === "=") { e.preventDefault(); zoomBy(1.2); }
    if (e.key === "-" || e.key === "_") { e.preventDefault(); zoomBy(1 / 1.2); }
    if (e.key === "0") { e.preventDefault(); setView(fit()); }
  });

  const zoomBar = h("div", { cls: "csx-zoom" },
    h("button", { cls: "csx-icon-btn csx-ghost", title: "Zoom out (-)", "aria-label": "Zoom out", onclick: () => zoomBy(1 / 1.2) }, iconEl("zoom-out")),
    zoomTxt,
    h("button", { cls: "csx-icon-btn csx-ghost", title: "Zoom in (+)", "aria-label": "Zoom in", onclick: () => zoomBy(1.2) }, iconEl("zoom-in")),
    h("button", { cls: "csx-ghost", title: "Fit the whole board (0)", onclick: () => setView(fit()) }, iconEl("maximize"), "Fit"));
  for (const b of zoomBar.querySelectorAll("button")) b.addEventListener("pointerdown", (e) => e.stopPropagation());
  const used = new Set(p.shots.map((s) => s.function).filter(Boolean));
  const legend = used.size ? h("div", { cls: "csx-legend" }, (vocab?.functions || []).filter((f) => used.has(f.value)).map((f) => h("span", {}, h("i", { style: { background: f.colour } }), f.label))) : null;
  wrap.append(zoomBar);
  if (legend) { legend.addEventListener("pointerdown", (e) => e.stopPropagation()); wrap.append(legend); }

  requestAnimationFrame(() => {
    if (!view || !Number.isFinite(view.zoom)) view = fit();
    view.zoom = clampZoom(view.zoom);
    apply();
    if (ctx.focus) wrap.focus({ preventScroll: true });
  });
  return { wrap, layout: lay, scrollTo: (id) => { const el = cardEls.get(id); if (el) el.classList.add("csx-sel"); } };
}

export function renderFilm(container, ctx) {
  const { h, S } = ctx;
  const p = S.p;
  const models = p.settings?.models || [];
  const modelOf = (s) => models.find((m) => m.id === (s.model || p.default_model)) || {};
  const total = h("b", {}, "");
  const head = h("div", { cls: "csx-film-head" }, iconEl("film", 16), h("span", {}, "Timing"), total,
    h("span", {}, `target ${p.target_length_s || 0} s`), h("span", { cls: "csx-spacer" }), h("span", {}, "Drag the right edge of a shot to change its length."));
  const track = h("div", { cls: "csx-film-track" });
  const film = h("div", { cls: "csx-film" }, head, track);
  container.append(film);
  const draw = () => {
    track.innerHTML = "";
    const width = Math.max(320, (track.clientWidth || container.clientWidth || 1000) - 4);
    const f = filmSegments(p.shots, width, p.target_length_s);
    const tg = parseFloat(p.target_length_s) || 0;
    const off = tg ? Math.abs(f.total - tg) / tg * 100 : 0;
    total.textContent = `${f.total} s`;
    total.className = tg && off > (parseFloat(p.tolerance_pct) || 0) ? "csx-warn" : "";
    const byId = new Map(p.shots.map((s) => [s.id, s]));
    for (const sg of f.segs) {
      const s = byId.get(sg.id);
      const fi = fnInfo(ctx.vocab, s.function);
      const lab = h("span", {}, `${s.id} · ${fmtLen(s.length_s)}`);
      const seg = h("div", { cls: "csx-film-seg" + (S.sel.shot === s.id ? " csx-sel" : ""), style: { width: sg.w + "px" }, title: `${s.id} ${s.title || ""}`, onclick: () => ctx.select(s.id, true) },
        s.start_frame ? h("img", { src: ctx.fileSrc(s.start_frame, 160), alt: "", loading: "lazy" }) : null,
        h("i", { style: { background: fi ? fi.colour : "transparent" } }), lab);
      const grip = h("div", { cls: "csx-film-grip", title: "Drag to change the length", onclick: (e) => e.stopPropagation() });
      grip.addEventListener("pointerdown", (e) => {
        e.stopPropagation(); e.preventDefault();
        const m = modelOf(s), sx = e.clientX, start = parseFloat(s.length_s) || 0;
        grip.setPointerCapture(e.pointerId);
        const move = (ev) => {
          const v = snapLength(start + (ev.clientX - sx) / f.px, m.min_shot_s || 0.5, m.max_shot_s || 60);
          s.length_s = v; seg.style.width = Math.max(16, v * f.px) + "px"; lab.textContent = `${s.id} · ${fmtLen(v)}`;
          total.textContent = `${Math.round(p.shots.reduce((a, x) => a + (parseFloat(x.length_s) || 0), 0) * 100) / 100} s`;
        };
        const up = () => { grip.removeEventListener("pointermove", move); grip.removeEventListener("pointerup", up); if ((parseFloat(s.length_s) || 0) !== start) { ctx.dirty(); ctx.render(); } };
        grip.addEventListener("pointermove", move); grip.addEventListener("pointerup", up);
      });
      seg.append(grip);
      track.append(seg);
    }
    if (f.targetX !== null) track.append(h("div", { cls: "csx-film-target", style: { left: f.targetX + "px" }, title: `target ${tg} s` }));
  };
  requestAnimationFrame(draw);
  return film;
}

export function fmtLen(v) { const n = parseFloat(v) || 0; return (Math.round(n * 10) / 10).toString(); }
function firstWords(t) { const w = String(t || "").split(/\s+/).slice(0, 8).join(" "); return w; }
function shortCut(c) { return { "match cut": "match", "dissolve 0.5s": "dissolve", "hold into end card": "hold", continues: "continues" }[c] || c; }
export { orderedShots, CARD };
