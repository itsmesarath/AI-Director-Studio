// Outline step (v3): one line about the story -> beats -> scenes with who is in them and where.
// Names that do not exist yet are kept as ?Name placeholders (dashed chips). You can plan shots with
// placeholders; only Frames and Animate wait until every placeholder has a Cast card or a World place.
// Suggest, Import and Templates return previews; the app adds them to the project here, so Undo works.
import { iconEl } from "./icons.js";
import * as OL from "./outline_logic.js";
import { newVoice } from "./sound_logic.js";

export function newCastCard(p, name) {
  const base = OL.slugId(name); let id = base, n = 2;
  while ((p.cast || []).some((c) => c.id === id)) id = `${base}_${n++}`;
  const c = { id, name: String(name).trim(), identity_line: "", refs: {}, wardrobe: {}, props: [], never_changes: [], identity_locked: false, voice: newVoice() };
  (p.cast = p.cast || []).push(c);
  return c;
}
export function newPlace(p, name) {
  const base = OL.slugId(name); let id = base, n = 2;
  while ((p.world || []).some((w) => w.id === id)) id = `${base}_${n++}`;
  const w = { id, name: String(name).trim(), fixed_description: "", landmarks: [], standpoints: {}, walls: [], panoramas: {}, lens_profile: { default_mm: 35, min_mm: 18, max_mm: 85 } };
  (p.world = p.world || []).push(w);
  return w;
}

// A chip for a cast member or place: solid = ready, dashed = waiting (with Create), "matches" = can bind.
export function refChip(ctx, ref, kind, opts = {}) {
  const { h, S } = ctx;
  const st = OL.refState(S.p, ref, kind);
  const label = kind === "cast" ? "character" : "place";
  const kids = [h("span", { cls: "csx-refchip-name" }, st.name || "?")];
  if (st.state === "missing" && opts.create !== false) {
    kids.push(h("button", { cls: "csx-refchip-act", title: `Create ${st.name} in ${kind === "cast" ? "Cast" : "World"}`, "aria-label": `Create ${label} ${st.name}`,
      onclick: (e) => { e.stopPropagation(); ctx.createRef(kind, st.name); } }, iconEl("plus", 12), "Create"));
  }
  if (opts.remove) kids.push(h("button", { cls: "csx-refchip-x", "aria-label": `Remove ${st.name}`, title: "Remove from this scene", onclick: (e) => { e.stopPropagation(); opts.remove(); } }, iconEl("x", 12)));
  const title = st.state === "ready" ? `${st.name} is in ${kind === "cast" ? "Cast" : "World"}` : st.state === "bindable" ? `Matches ${st.id}; it links up automatically` : `${st.name} does not exist yet. Frames wait until you create this ${label}.`;
  return h("span", { cls: `csx-refchip csx-ref-${st.state} csx-ref-${kind}`, title }, kind === "cast" ? null : iconEl("map", 12), ...kids);
}

// v7: shots planned outside the Outline (older projects) show up here instead of an empty "No scenes yet".
function orphanPanel(ctx, outlineScenes) {
  const { h, S } = ctx;
  const p = S.p;
  const known = new Set(outlineScenes.map((sc) => String(sc.id)));
  const by = {};
  for (const s of p.shots || []) { const k = String(s.scene ?? 1); if (!known.has(k)) by[k] = (by[k] || 0) + 1; }
  const ids = Object.keys(by);
  if (!ids.length) return null;
  return h("div", { cls: "csx-orphans" }, ids.map((k) => h("div", { cls: "csx-row csx-orphan" }, iconEl("film", 15),
    h("span", {}, h("b", {}, `Scene ${k}`), ` · ${by[k]} shot${by[k] === 1 ? "" : "s"} planned (in Plan shots), no outline card yet.`), h("span", { cls: "csx-spacer" }),
    h("button", { onclick: () => { const sc = (p.scenes || []).find((x) => String(x.id) === k); const id = isNaN(+k) ? k : +k;
      if (sc) { sc.needs = sc.needs || { cast: [], location: "" }; sc.slug = sc.slug || sc.title || `Scene ${k}`; } else OL.addScenes(p, [{ id, title: `Scene ${k}`, slug: `SCENE ${k}`, idea: "", needs: { cast: [], location: "" } }]);
      ctx.dirty(); ctx.render(); ctx.toast(`Scene ${k} is on the outline. Undo takes it back.`, "pass"); } }, iconEl("plus", 14), "Add it to the outline"))));
}

function sceneCard(ctx, sc, i) {
  const { h, S } = ctx;
  const p = S.p;
  sc.needs = sc.needs || { cast: [], location: "" };
  sc.needs.cast = sc.needs.cast || [];
  const shots = (p.shots || []).filter((s) => String(s.scene) === String(sc.id));
  const addIn = h("input", { id: `csx-add-${sc.id}`, placeholder: "Add a character", "aria-label": `Add a character to scene ${sc.id}`, list: "csx-castlist", size: 14 });
  const addCast = () => {
    const v = addIn.value.trim(); if (!v) return;
    const exact = (p.cast || []).find((c) => c.id === v || (c.name || "").toLowerCase() === v.toLowerCase());
    const ref = exact ? exact.id : OL.makePh(v);
    if (!sc.needs.cast.includes(ref)) sc.needs.cast.push(ref);
    addIn.value = ""; ctx.dirty(); ctx.render();
  };
  addIn.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addCast(); } });
  const locIn = h("input", { id: `csx-where-${sc.id}`, placeholder: "Where", "aria-label": `Place for scene ${sc.id}`, list: "csx-placelist", size: 14, value: sc.needs.location ? OL.phName(OL.isPh(sc.needs.location) ? sc.needs.location : ((p.world || []).find((w) => w.id === sc.needs.location)?.name || sc.needs.location)) : "" });
  locIn.addEventListener("change", () => {
    const v = locIn.value.trim();
    const exact = (p.world || []).find((w) => w.id === v || (w.name || "").toLowerCase() === v.toLowerCase());
    sc.needs.location = !v ? "" : exact ? exact.id : OL.makePh(v);
    ctx.dirty(); ctx.render();
  });
  const waits = [...sc.needs.cast.filter((r) => OL.refState(p, r, "cast").state === "missing"), ...(sc.needs.location && OL.refState(p, sc.needs.location, "place").state === "missing" ? [sc.needs.location] : [])];
  return h("article", { cls: "csx-scenecard", "aria-label": `Scene ${sc.id}` },
    h("div", { cls: "csx-scenecard-head" },
      h("label", { cls: "csx-scene-no", for: `csx-slug-${sc.id}`, title: "Scene heading" }, String(i + 1).padStart(2, "0")),
      (() => { const t = ctx.inp(sc, "slug", { placeholder: "INT. CAVE - NIGHT" }); t.id = `csx-slug-${sc.id}`; t.setAttribute("aria-label", `Scene ${i + 1} heading`); return t; })(),
      h("span", { cls: "csx-spacer" }),
      h("label", { cls: "csx-dim csx-target" }, ctx.inp(sc, "target_s", { type: "number", placeholder: "auto" }), "s")),
    ctx.field("What happens", ctx.inp(sc, "idea", { type: "textarea", rows: 2, placeholder: "Who does what, and where" }), true),
    h("div", { cls: "csx-chiprow" }, h("label", { cls: "csx-dim", for: `csx-add-${sc.id}` }, "Who"),
      sc.needs.cast.map((r, k) => refChip(ctx, r, "cast", { remove: () => { sc.needs.cast.splice(k, 1); ctx.dirty(); ctx.render(); } })),
      addIn, h("button", { cls: "csx-ghost", onclick: addCast, "aria-label": "Add character" }, iconEl("plus", 14))),
    h("div", { cls: "csx-chiprow" }, h("label", { cls: "csx-dim", for: `csx-where-${sc.id}` }, "Where"), sc.needs.location ? refChip(ctx, sc.needs.location, "place") : null, locIn),
    (sc.dialogue || []).length ? h("details", { cls: "csx-dim" }, h("summary", {}, `${sc.dialogue.length} lines of dialogue`),
      h("ul", { cls: "csx-notes" }, sc.dialogue.slice(0, 30).map((d) => h("li", {}, h("b", {}, OL.phName(d.speaker) + ": "), d.line)))) : null,
    shots.length && !(sc.idea || "").trim() && !sc.needs.cast.length && !sc.needs.location ? h("div", { cls: "csx-row csx-orphan" }, iconEl("info", 14),
      h("span", {}, "This card is empty but its shots know who and where."), h("span", { cls: "csx-spacer" }),
      h("button", { onclick: () => { // v7: fills only the blank parts of the card from its planned shots (Undo takes it back)
        const ids = [...new Set(shots.flatMap((s) => (s.cast || []).map((c) => c.id)).filter(Boolean))];
        const loc = shots.map((s) => s.location).find(Boolean) || "";
        if (!sc.needs.cast.length) sc.needs.cast = ids;
        if (!sc.needs.location && loc) sc.needs.location = loc;
        if (!(sc.idea || "").trim()) sc.idea = shots.map((s) => s.title).filter(Boolean).slice(0, 3).join(", ");
        if (!(sc.slug || "").trim()) sc.slug = `SCENE ${sc.id}`;
        ctx.dirty(); ctx.render(); ctx.toast("Filled the empty parts of the card from its shots. Undo takes it back.", "pass"); } }, iconEl("wand", 14), "Fill from its shots")) : null,
    h("div", { cls: "csx-scenecard-foot" },
      h("span", { cls: "csx-dim" }, shots.length ? `${shots.length} shots planned` : "No shots yet",
        sc.plan_with ? ` · coverage: ${String(sc.plan_with).replace(/_/g, " ")}` : "",
        waits.length ? ` · waits for ${waits.map(OL.phName).join(", ")}` : ""),
      h("span", { cls: "csx-spacer" }),
      shots.length ? null : h("button", { cls: "csx-ghost", onclick: async () => { if (await ctx.confirmBox("Remove scene", `Remove scene ${sc.id} from the outline? It has no shots. Undo brings it back.`, "Remove", true)) { p.scenes = p.scenes.filter((x) => x !== sc); ctx.dirty(); ctx.render(); } } }, "Remove"),
      h("button", { cls: shots.length ? "" : "csx-primary", onclick: () => ctx.planScene(sc) }, iconEl("wand"), shots.length ? "Plan again" : "Plan shots for this scene")));
}

export function renderOutline(body, ctx) {
  const { h, S } = ctx;
  const p = S.p;
  p.outline = p.outline || { logline: "", beats: [] };
  p.scenes = p.scenes || [];
  const outlineScenes = p.scenes.filter((sc) => sc.needs || sc.slug || !(p.shots || []).length);
  const status = h("div", { cls: "csx-dim", role: "status" });
  const count = h("select", { "aria-label": "How many scenes" }, h("option", { value: "3" }, "3 scenes"), ["1", "2", "4", "5"].map((n) => h("option", { value: n }, `${n} scene${n === "1" ? "" : "s"}`)));
  const target = h("input", { type: "number", min: 6, step: 1, value: p.target_length_s || 60, "aria-label": "Total length in seconds", style: { width: "6em" } });
  const suggest = h("button", { cls: "csx-primary" }, iconEl("wand"), "Suggest scenes");
  suggest.onclick = async () => {
    if (!String(p.outline.logline || "").trim()) { status.textContent = "Write one line about your story first."; status.className = "csx-warn"; return; }
    const j = await ctx.POST("/cs/api/outline/suggest", { logline: p.outline.logline, target_s: parseFloat(target.value) || 60, scenes: parseInt(count.value) || 3, start_id: OL.nextSceneId(p) });
    if (!j.ok) { status.textContent = j.error; status.className = "csx-warn"; return; }
    OL.addScenes(p, j.scenes, j.beats, j.logline);
    ctx.dirty(); ctx.render(); ctx.toast(`Added ${j.scenes.length} scenes. Undo (Ctrl+Z) takes them back.`, "pass");
  };
  const waiting = OL.waiting(p);
  const castList = h("datalist", { id: "csx-castlist" }, (p.cast || []).map((c) => h("option", { value: c.name || c.id })));
  const placeList = h("datalist", { id: "csx-placelist" }, (p.world || []).map((w) => h("option", { value: w.name || w.id })));
  const waitPanel = waiting.cast.length || waiting.places.length ? h("div", { cls: "csx-panel csx-waiting" },
    h("h3", {}, "Still to create"),
    h("p", { cls: "csx-lede" }, "Plan shots any time. Frames and Animate wait until each name below has a Cast card or a World place."),
    waiting.cast.length ? h("div", { cls: "csx-chiprow" }, h("span", { cls: "csx-dim" }, "Cast"), waiting.cast.map((e) => refChip(ctx, e.ref, "cast"))) : null,
    waiting.places.length ? h("div", { cls: "csx-chiprow" }, h("span", { cls: "csx-dim" }, "World"), waiting.places.map((e) => refChip(ctx, e.ref, "place"))) : null) : null;
  const beats = (p.outline.beats || []);
  const beatPanel = beats.length ? h("details", { cls: "csx-panel", open: beats.length <= 8 }, h("summary", {}, h("b", {}, `Beats (${beats.length})`)),
    h("ol", { cls: "csx-beats" }, beats.map((b, k) => h("li", {}, h("label", { cls: "csx-dim", for: `csx-beat-${k}` }, `Scene ${b.scene} · ${b.kind || "beat"}`),
      (() => { const t = ctx.inp(b, "text"); t.id = `csx-beat-${k}`; return t; })(), h("button", { cls: "csx-ghost", "aria-label": "Remove beat", onclick: () => { beats.splice(k, 1); ctx.dirty(); ctx.render(); } }, iconEl("x", 12)))))) : null;
  body.append(h("div", { cls: "csx-outline" },
    castList, placeList,
    h("section", { cls: "csx-panel csx-logline" },
      h("h2", {}, h("label", { for: "csx-logline-text" }, "Your story in one line")),
      h("p", { cls: "csx-lede" }, "Say who wants what, and what gets in the way. Scenes come next, then the people and places, then the shots."),
      (() => { const t = ctx.inp(p.outline, "logline", { type: "textarea", rows: 2, placeholder: "A young mother hides her baby in a cave while a storm god searches for him" }); t.id = "csx-logline-text"; return t; })(),
      h("div", { cls: "csx-row csx-row-end" }, suggest, ctx.field("Scenes", count), ctx.field("Total seconds", target), h("span", { cls: "csx-spacer" }),
        h("button", { onclick: () => openImport(ctx) }, iconEl("file-text"), "Import a script"),
        h("button", { onclick: () => openTemplates(ctx) }, iconEl("layout-template"), "Templates")),
      status),
    waitPanel, beatPanel,
    orphanPanel(ctx, outlineScenes),
    outlineScenes.length ? h("div", { cls: "csx-scenegrid" }, outlineScenes.map((sc, i) => sceneCard(ctx, sc, i)),
      h("button", { cls: "csx-scenecard csx-scenecard-add", onclick: () => { OL.addScenes(p, [{ id: OL.nextSceneId(p), idea: "", needs: { cast: [], location: "" } }]); ctx.dirty(); ctx.render(); } }, iconEl("plus", 18), "Add a scene"))
      : h("div", { cls: "csx-first" }, h("p", {}, "No scenes yet. Suggest them from your line, import a script, or start from a template."),
        h("button", { onclick: () => { OL.addScenes(p, [{ id: OL.nextSceneId(p), idea: "", needs: { cast: [], location: "" } }]); ctx.dirty(); ctx.render(); } }, iconEl("plus"), "Add a scene by hand"))));
}

// ---------------------------------------------------------------- Import a script
export function openImport(ctx) {
  const { h, S } = ctx;
  const ta = h("textarea", { rows: 12, style: { width: "100%" }, placeholder: "Paste a Fountain screenplay here, or pick a .fountain / .fdx file.", "aria-label": "Script text" });
  let kind = "";
  const file = h("input", { type: "file", accept: ".fountain,.spmd,.txt,.fdx", "aria-label": "Script file", onchange: async () => {
    const f = file.files[0]; if (!f) return;
    if (f.size > 2 * 1024 * 1024) return ctx.toast("That file is larger than 2 MB.", "warn");
    ta.value = await f.text(); kind = /\.fdx$/i.test(f.name) ? "fdx" : "fountain"; preview.click();
  } });
  const out = h("div", {});
  let got = null;
  const preview = h("button", { onclick: async () => {
    const j = await ctx.POST("/cs/api/import_script", { text: ta.value, kind: kind || undefined, start_id: OL.nextSceneId(S.p) });
    out.innerHTML = ""; got = null;
    if (!j.ok) { out.append(h("div", { cls: "csx-warn" }, j.error)); return; }
    got = j;
    out.append(h("p", {}, `${j.scenes.length} scenes, about ${Math.round(j.total_s)} s. Characters: ${j.cast_needed.map(OL.phName).join(", ") || "none"}. Places: ${j.locations_needed.map(OL.phName).join(", ") || "none"}.`),
      h("ol", { cls: "csx-notes" }, j.scenes.slice(0, 40).map((sc) => h("li", {}, h("b", {}, sc.slug || sc.title), ` · ${sc.target_s} s · ${(sc.needs.cast || []).map(OL.phName).join(", ")}`))));
  } }, "Preview");
  const bg = h("div", { cls: "csx-modal-bg" });
  const close = () => bg.remove();
  bg.append(h("div", { cls: "csx-modal", role: "dialog", "aria-label": "Import a script" },
    h("h3", {}, "Import a script"),
    h("p", { cls: "csx-lede" }, "Fountain or Final Draft (.fdx). Scene headings become scenes; character names become people to create. Read on this computer; nothing is uploaded."),
    h("div", { cls: "csx-row" }, file), ta, h("div", { cls: "csx-row" }, preview), out,
    h("div", { cls: "csx-credit" }, "Script reading by screenplay-tools, Ian Thomas, MIT licence."),
    h("div", { cls: "csx-row csx-right" }, h("button", { onclick: close }, "Cancel"),
      h("button", { cls: "csx-primary", onclick: () => {
        if (!got) return preview.click();
        OL.addScenes(S.p, got.scenes, got.beats, got.title || "");
        close(); ctx.dirty(); ctx.render(); ctx.toast(`Added ${got.scenes.length} scenes. Undo takes them back.`, "pass");
      } }, "Add to outline"))));
  bg.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  document.body.append(bg); ta.focus();
}

// ---------------------------------------------------------------- Templates gallery
function diagram(h, t) {
  // Tiny top-down sketch: people as dots, the action line between the first two, camera wedge below.
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "-6 -6 12 12"); svg.setAttribute("class", "csx-tpl-svg"); svg.setAttribute("aria-hidden", "true");
  const add = (tag, a) => { const e = document.createElementNS(ns, tag); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); svg.append(e); return e; };
  const scenes = t.kind === "outline" ? t.scenes || [] : [t];
  const bl = Object.values((scenes[0] && scenes[0].blocking) || {});
  if (bl.length >= 2) add("line", { x1: bl[0][0], y1: -bl[0][1], x2: bl[1][0], y2: -bl[1][1], class: "csx-tpl-axis" });
  bl.forEach((xy, k) => add("circle", { cx: xy[0], cy: -xy[1], r: 0.8, class: k ? "csx-tpl-b" : "csx-tpl-a" }));
  if (!bl.length) scenes.forEach((_, k) => add("rect", { x: -5 + k * 3.6, y: -1.2, width: 3, height: 2.4, rx: 0.3, class: "csx-tpl-a" }));
  add("path", { d: "M0 4.6 L-1.6 2.2 L1.6 2.2 Z", class: "csx-tpl-cam" });
  return svg;
}

export async function openTemplates(ctx) {
  const { h, S } = ctx;
  const p = S.p;
  const j = await ctx.GET("/cs/api/templates");
  if (!j.ok) return ctx.toast(j.error, "fail");
  const bg = h("div", { cls: "csx-modal-bg" });
  const close = () => bg.remove();
  const grid = h("div", { cls: "csx-tpl-grid" });
  const form = h("div", {});
  const pick = (t) => {
    form.innerHTML = "";
    const scenes = t.kind === "outline" ? t.scenes : [t];
    const slots = [...new Set(scenes.flatMap((sc) => (sc.needs && sc.needs.cast) || []))];
    const ins = {};
    const rows = slots.map((r) => { const i = h("input", { list: "csx-castlist-t", placeholder: OL.phName(r), "aria-label": OL.phName(r) }); ins[r] = i; return ctx.field(OL.phName(r), i); });
    const place = h("input", { list: "csx-placelist-t", placeholder: "Leave blank to name it later", "aria-label": "Place" });
    form.append(h("h4", {}, t.label), h("p", { cls: "csx-lede" }, t.description || ""),
      h("datalist", { id: "csx-castlist-t" }, (p.cast || []).map((c) => h("option", { value: c.name || c.id }))),
      h("datalist", { id: "csx-placelist-t" }, (p.world || []).map((w) => h("option", { value: w.name || w.id }))),
      h("div", { cls: "csx-planner-grid" }, rows, scenes.length === 1 ? ctx.field("Where", place) : null),
      h("div", { cls: "csx-row csx-right" }, h("button", { cls: "csx-primary", onclick: async () => {
        const names = { _labels: {} };
        for (const r of slots) {
          const v = ins[r].value.trim(); if (!v) continue;
          const c = (p.cast || []).find((x) => x.id === v || (x.name || "").toLowerCase() === v.toLowerCase());
          if (c) { names[r] = c.id; names._labels[c.id] = c.name || c.id; } else names[r] = OL.makePh(v);
        }
        const pv = place.value.trim();
        const w = pv && (p.world || []).find((x) => x.id === pv || (x.name || "").toLowerCase() === pv.toLowerCase());
        const r = await ctx.POST("/cs/api/templates/instantiate", { id: t.id, start_id: OL.nextSceneId(p), cast_names: names, place: w ? w.id : pv ? OL.makePh(pv) : undefined, place_label: w ? (w.name || w.id) : pv || undefined });
        if (!r.ok) return ctx.toast(r.error, "fail");
        OL.addScenes(p, r.scenes, [], r.logline || "");
        close(); ctx.dirty(); ctx.render(); ctx.toast(`Added ${r.scenes.length} scene${r.scenes.length === 1 ? "" : "s"} from "${t.label}". Undo takes ${r.scenes.length === 1 ? "it" : "them"} back.`, "pass");
      } }, iconEl("plus"), "Add to outline")));
    grid.querySelectorAll(".csx-tpl").forEach((el) => el.classList.toggle("csx-on", el.dataset.id === t.id));
  };
  for (const t of j.templates) {
    grid.append(h("button", { cls: "csx-tpl", "data-id": t.id, onclick: () => pick(t) }, diagram(h, t),
      h("b", {}, t.label), h("span", { cls: "csx-dim" }, t.kind === "outline" ? `${(t.scenes || []).length} scenes` : `${t.target_s || ""} s · ${String(t.coverage || "").replace(/_/g, " ")}`),
      t.source === "user" ? h("span", { cls: "csx-pill" }, "yours") : null));
  }
  bg.append(h("div", { cls: "csx-modal csx-planner", role: "dialog", "aria-label": "Templates" },
    h("div", { cls: "csx-row" }, h("h3", { style: { margin: 0 } }, "Start from a template"), h("span", { cls: "csx-spacer" }), h("button", { cls: "csx-icon-btn csx-ghost", "aria-label": "Close", onclick: close }, iconEl("x"))),
    h("p", { cls: "csx-lede" }, "Each template sets who is in the scene, where they stand and how it is covered. Put your own JSON templates in user/default/continuity_studio/templates/."),
    grid, form));
  bg.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  document.body.append(bg);
  grid.querySelector("button")?.focus();
}

// Compact chips for a shot: who (dashed when waiting), camera, lens, set frame still to capture.
export function shotChips(ctx, s, opts = {}) {
  const { h, S } = ctx;
  const out = [];
  for (const c of s.cast || []) {
    const r = typeof c === "object" ? c.id : c;
    if (!r) continue;
    const st = OL.refState(S.p, r, "cast");
    out.push(h("span", { cls: `csx-refchip csx-ref-${st.state} csx-ref-mini`, title: st.state === "missing" ? `${st.name} is not in Cast yet` : st.name }, st.name));
  }
  if (opts.place && s.location) {
    const st = OL.refState(S.p, s.location, "place");
    out.push(h("span", { cls: `csx-refchip csx-ref-${st.state} csx-ref-mini csx-ref-place` }, iconEl("map", 11), st.name));
  }
  if (s.needs_set_frame) out.push(h("span", { cls: "csx-chip csx-chip-warn", title: "No camera in World sees this framing. Capture a set frame from the suggested spot before Frames." }, iconEl("camera", 11), "new camera spot"));
  else if (s.standpoint && opts.camera !== false) out.push(h("span", { cls: "csx-chip", title: "Camera / standpoint in World" }, iconEl("camera", 11), s.standpoint));
  if (s.lens_mm && opts.lens !== false) out.push(h("span", { cls: "csx-chip", title: s.lens || "" }, `${Math.round(s.lens_mm)} mm`));
  if (opts.side && s.side_of_axis) out.push(h("span", { cls: "csx-chip", title: "Which side of the line of action the camera is on" }, s.side_of_axis === "on the line" ? "on the line" : `side ${s.side_of_axis}`));
  return out;
}
