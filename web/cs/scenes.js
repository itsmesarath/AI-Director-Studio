// v2 Scenes step: one page per scene. Place first, then objects, then characters; continuity from the previous scene;
// the prompt fields; reference slots; a dry run per clip. Images go through /cs/api/library* (versions are never
// overwritten, approve and lock are explicit clicks). Nothing here generates or queues anything.
import * as L from "./scene_logic.js";
import { iconEl } from "./icons.js";

const API_NOTE = "No API image provider is set up. Adding one needs its key in the environment, and every run shows a cost card and waits for your yes.";

// ---------------------------------------------------------------- make an image from a recipe (one typed GENERATE = one run)
async function makeImage(ctx, a) {
  const { h, S } = ctx;
  const lib = S.p.library || { assets: {} };
  const ch = L.recipeChoices(lib, a);
  const st = { recipe: ch.def, parent: ch.related[0] || "", change: "", new_design: false, keep_unchanged: true, engine: "", seed: 1 };
  const out = h("div", {});
  const recipeSel = h("select", { onchange: () => { st.recipe = recipeSel.value; preview(); } }, ch.list.map((r) => h("option", { value: r, selected: r === st.recipe }, L.RECIPE_LABEL[r] || r)));
  const parentSel = h("select", { onchange: () => { st.parent = parentSel.value; preview(); } },
    [a.id, ...ch.related].filter((x, i, s) => s.indexOf(x) === i && (x !== a.id || L.approvedVersion(a))).map((id) => h("option", { value: id, selected: id === st.parent }, id)));
  const change = h("input", { placeholder: "what changes (for a variant, state or edit)", style: { flex: 1 }, onchange: () => { st.change = change.value; preview(); } });
  const nd = h("input", { type: "checkbox", onchange: () => { st.new_design = nd.checked; preview(); } });
  const seed = h("input", { type: "number", value: 1, step: 1, style: { width: "5em" }, onchange: () => { st.seed = +seed.value || 1; } });
  const engSel = h("select", { onchange: () => { st.engine = engSel.value; preview(); } });
  const keep = h("input", { type: "checkbox", checked: true, onchange: () => { st.keep_unchanged = keep.checked; } });
  const keepRow = h("label", { cls: "csx-dim", title: "After the run, everything the edit did not change is copied back from Picture 1, so the unchanged parts match it exactly. Skipped by itself when most of the picture changed (a relight or a new angle)." },
    keep, " Keep the unchanged parts pixel-exact (paste back from Picture 1)");
  let last = null;
  async function preview() {
    const j = await ctx.POST("/cs/api/library/recipe", { name: S.name, id: a.id, ...st, parent: st.parent || undefined });
    last = j;
    if (!j.ok) { out.replaceChildren(h("div", { cls: "csx-fail" }, j.error)); return; }
    engSel.replaceChildren(...(j.engines || []).map((e) => h("option", { value: e.id, selected: j.engine && e.id === j.engine.id, disabled: !e.usable },
      `${e.label}${e.usable ? "" : " (not ready)"}`)));
    const e = j.engine;
    out.replaceChildren(
      h("div", { cls: "csx-row" }, e ? h("span", { cls: "csx-pill " + (e.badge === "red" ? "csx-fail" : e.badge === "amber" ? "csx-warn" : "csx-pass") }, e.licence || e.badge) : h("span", { cls: "csx-fail" }, "no engine ready for this"),
        e ? h("span", { cls: "csx-dim" }, ` ~${e.est_s ?? "?"} s · ${e.vram_gb ?? "?"} GB VRAM · local, free`) : null),
      (j.plan.warnings || []).map((w) => h("div", { cls: "csx-warn" }, w)),
      j.plan.inputs.length ? h("div", { cls: "csx-row csx-slots" }, j.plan.inputs.map((i, n) => h("div", { cls: "csx-slot" },
        h("div", { cls: "csx-slot-label" }, `Picture ${n + 1}: ${i.asset} v${i.version} (approved)`), h("img", { src: ctx.fileSrc(i.file, 200) })))) : h("div", { cls: "csx-dim" }, "No input image: a new design."),
      j.plan.keep_unchanged ? keepRow : null,
      h("pre", { cls: "csx-card" }, j.plan.prompt));
  }
  const body = h("div", {},
    h("div", { cls: "csx-row" }, ctx.field("Recipe", recipeSel), ctx.field("Made from", parentSel), ctx.field("Seed", seed)),
    h("div", { cls: "csx-row" }, change),
    ch.scratchNeedsNewDesign ? h("label", { cls: "csx-dim" }, nd, " This is a new design, not a version of ", ch.related.join(", ")) : null,
    h("div", { cls: "csx-row" }, ctx.field("Engine", engSel)), out);
  await preview();
  const go = await ctx.modal(`Make an image for ${a.id}`, body, [["Cancel", false], ["Generate…", true, "csx-primary"]]);
  if (!go || !last || !last.ok || !last.engine) return;
  const typed = await ctx.promptBox("Generate image", `${last.engine.label} · ${last.engine.licence || ""}\nOne local image run. The result is saved as a new DRAFT version of ${a.id}; nothing is replaced.\n\nType ${last.confirm} to go ahead:`);
  if (String(typed || "").trim() !== last.confirm) return ctx.toast("Not generated", "info");
  const j = await ctx.serverAction("/cs/api/library/generate", { id: a.id, ...st, keep_unchanged: !!(last.plan.keep_unchanged && st.keep_unchanged), parent: st.parent || undefined, engine: last.engine.id, confirm: last.confirm, client_id: ctx.clientId });
  if (j.ok) ctx.toast("Queued. When it has finished, click Collect finished images.", "pass", 6000);
}

function readFile(file) {
  return new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(file); });
}

export function renderScenes(body, ctx) {
  const { h, S } = ctx;
  const p = S.p;
  const scenes = p.scenes || [];
  if (!scenes.length) {
    body.append(h("div", { cls: "csx-first" }, h("h2", {}, "No scenes yet"), h("p", {}, "Paste the whole script below: the director splits it into scenes. Or import a director package, or write the Outline first.")),
      scriptPanel(ctx, true), packagePanel(ctx));
    return;
  }
  if (!scenes.some((sc) => String(sc.id) === String(S.sel.scene))) S.sel.scene = scenes[0].id;
  const sc = scenes.find((x) => String(x.id) === String(S.sel.scene));
  const lib = p.library || { assets: {}, locations: {}, lights: {} };
  const side = h("nav", { cls: "csx-side", "aria-label": "Scenes" }, scenes.map((x) => {
    const sm = L.sceneSummary(p, x);
    return h("button", { cls: String(x.id) === String(sc.id) ? "csx-on" : "", onclick: () => { S.sel.scene = x.id; ctx.render(); } },
      h("span", {}, `${x.id}. ${sm.title}`), h("span", { cls: "csx-dim" }, ` ${sm.shots} shots · ${sm.length_s} s `),
      h("span", { cls: "csx-pill " + (sm.ready ? "csx-pass" : "csx-warn") }, sm.ready ? "ready" : `${sm.todo} to do`));
  }));
  const main = h("div", { cls: "csx-scene" });
  const count = h("div", { cls: "csx-row" }, h("span", {}, "Scenes: ", h("b", {}, String(scenes.length))),
    h("button", { cls: "csx-ghost", "aria-label": "One scene fewer", disabled: scenes.length < 2, onclick: () => changeCount(ctx, scenes.length - 1) }, "−"),
    h("button", { cls: "csx-ghost", "aria-label": "One scene more", onclick: () => changeCount(ctx, scenes.length + 1) }, "+"));
  body.append(episodePanel(ctx, lib), scriptPanel(ctx, false), packagePanel(ctx), h("div", { cls: "csx-world" }, h("div", {}, count, side), main));
  drawScene(main, ctx, sc, lib);
}

// ---------------------------------------------------------------- episode sentences (pasted word for word)
function episodePanel(ctx, lib) {
  const { h } = ctx;
  const f = { style_line: lib.style_line || "", negative_rules: lib.negative_rules || "" };
  const ta = (k, rows, ph) => { const t = h("textarea", { rows, placeholder: ph }); t.value = f[k]; t.oninput = () => (f[k] = t.value); return t; };
  const kvText = (o) => Object.entries(o || {}).map(([k, v]) => `${k}: ${v}`).join("\n");
  const loc = h("textarea", { rows: 3, placeholder: "ep01_cave: inside the rock cave looking out at the cave mouth, ..." }); loc.value = kvText(lib.locations);
  const lig = h("textarea", { rows: 3, placeholder: "dawn: Soft early dawn, the sky purple and pink, no direct sun." }); lig.value = kvText(lib.lights);
  const parse = (t) => Object.fromEntries(t.value.split("\n").map((l) => [l.slice(0, l.indexOf(":")).trim(), l.slice(l.indexOf(":") + 1).trim()]).filter(([k, v]) => k && v));
  const save = async () => {
    const locs = parse(loc), ligs = parse(lig);
    for (const k of Object.keys(lib.locations || {})) if (!(k in locs)) locs[k] = null; // removed lines are removed
    for (const k of Object.keys(lib.lights || {})) if (!(k in ligs)) ligs[k] = null;
    const j = await ctx.serverAction("/cs/api/library/text", { fields: { ...f, locations: locs, lights: ligs } });
    if (j.ok) ctx.toast("Episode sentences saved", "pass", 1800);
  };
  return h("details", { cls: "csx-panel" }, h("summary", {}, h("b", {}, "Episode sentences"), h("span", { cls: "csx-dim" }, " · pasted word for word into every prompt")),
    h("div", { cls: "csx-row csx-row-end" },
      ctx.field("Style line", ta("style_line", 2, "Flat 2D anime cel-shaded characters inside a painted environment, vertical 9:16 frame."), true),
      ctx.field("Rules", ta("negative_rules", 2, "Nobody speaks and no mouth forms words. Natural real-time motion, never slow motion."), true)),
    h("div", { cls: "csx-row csx-row-end" }, ctx.field("Places (key: layout, one per line)", loc, true), ctx.field("Lights (key: sentence, one per line)", lig, true)),
    h("button", { cls: "csx-primary", onclick: save }, iconEl("save"), "Save sentences"));
}

// ---------------------------------------------------------------- one scene
function drawScene(main, ctx, sc, lib) {
  const { h, S } = ctx;
  const p = S.p;
  const r = L.readiness(sc, lib);
  const shots = L.shotsOf(p, sc);
  const len = shots.reduce((t, s) => t + (parseFloat(s.length_s) || 0), 0);
  const changed = () => { ctx.dirty(); };
  const header = h("section", { cls: "csx-panel" },
    h("div", { cls: "csx-row" }, h("h2", {}, `Scene ${sc.id}: ${sc.title || "untitled"}`), h("span", { cls: "csx-spacer" }),
      h("label", { cls: "csx-dim", title: "A locked scene is never merged away or split when the scene count changes" },
        h("input", { type: "checkbox", checked: !!sc.locked, onchange: (e) => { sc.locked = e.target.checked; changed(); } }), " Locked"),
      h("button", { cls: "csx-ghost", disabled: !!sc.locked, onclick: () => sceneOp(ctx, "split", sc) }, "Split"),
      h("button", { cls: "csx-ghost", disabled: !!sc.locked, onclick: () => sceneOp(ctx, "merge", sc) }, "Merge with next"),
      h("button", { cls: "csx-ghost", disabled: shots.length > 0, title: shots.length ? "Has shots: merge it instead" : "", onclick: () => sceneOp(ctx, "delete", sc) }, "Delete")),
    (sc.merge_notes || []).map((n) => h("div", { cls: "csx-warn" }, n)),
    h("div", { cls: "csx-row" }, h("span", { cls: "csx-pill " + (r.ready ? "csx-pass" : "csx-warn") }, r.ready ? "images ready" : `${r.block.length} to do`),
      h("span", { cls: "csx-dim" }, `${shots.length} shots · ${Math.round(len * 10) / 10} s`),
      (lib.jobs || []).some((j) => j.status === "queued") ? h("button", { onclick: async () => {
        const j = await ctx.serverAction("/cs/api/library/refresh", {});
        if (j.ok) ctx.toast(j.updated.length ? `New drafts: ${j.updated.join(", ")}. Approve the ones you want.` : "Still running.", j.updated.length ? "pass" : "info", 6000);
      } }, iconEl("rotate-ccw"), `Collect finished images (${(lib.jobs || []).filter((j) => j.status === "queued").length} running)`) : null),
    r.block.length || r.warn.length ? h("ul", { cls: "csx-dim" }, r.block.map((x) => h("li", { cls: "csx-fail" }, x)), r.warn.map((x) => h("li", {}, x))) : null,
    ctx.field("Script lines this scene covers", ctx.inp(sc, "script_excerpt", { type: "textarea", rows: 2 }), true));

  // 1. Place
  const locKeys = Object.keys(lib.locations || {}), lightKeys = Object.keys(lib.lights || {});
  const sel = (key, opts, ph) => {
    const s = h("select", { onchange: () => { sc[key] = s.value; changed(); ctx.render(); } }, h("option", { value: "" }, ph), opts.map((o) => h("option", { value: o, selected: sc[key] === o }, o)));
    if (sc[key] && !opts.includes(sc[key])) s.append(h("option", { value: sc[key], selected: true }, `${sc[key]} (no sentence yet)`));
    return s;
  };
  const plateId = L.plateFor(sc, lib);
  const place = h("section", { cls: "csx-panel" }, h("h3", {}, "1. Place"),
    h("p", { cls: "csx-dim" }, "The empty place, no people, in the scene's light. It is always Image 1."),
    h("div", { cls: "csx-row" }, ctx.field("Place", sel("location", locKeys, "Pick a place")), ctx.field("Light", sel("light", lightKeys, "Pick a light")), ctx.field("Time of day", ctx.inp(sc, "time_of_day", {}))),
    sc.location ? (plateId ? assetCard(ctx, lib.assets[plateId]) : newAssetButtons(ctx, "plate", `${sc.location} ${sc.light || ""}`.trim(), { location: sc.location, light: sc.light || "" }, () => {}))
      : h("div", { cls: "csx-dim" }, "Pick a place first. Add places and their layout sentence in Episode sentences above."));

  // 2. Objects
  const objects = h("section", { cls: "csx-panel" }, h("h3", {}, "2. Objects"),
    h("p", { cls: "csx-dim" }, "Things in this place that must look the same in every shot (a lamp, a cradle). Each alone on a plain background."),
    h("div", { cls: "csx-cards" }, (sc.objects || []).map((id) => lib.assets[id] ? assetCard(ctx, lib.assets[id], () => { sc.objects = L.toggleIn(sc.objects, id, false); changed(); ctx.render(); }) : h("div", { cls: "csx-fail" }, `${id} is not in the library`))),
    pickOrNew(ctx, lib, "object", sc.objects || [], (id) => { sc.objects = L.toggleIn(sc.objects, id, true); changed(); ctx.render(); }));

  // 3. Characters
  const chars = L.charactersAsEntries(sc.characters);
  const characters = h("section", { cls: "csx-panel" }, h("h3", {}, "3. Characters"),
    h("p", { cls: "csx-dim" }, "One figure per sheet, full body, plain grey background, flat light. The description sentences are pasted into the prompt word for word."),
    h("div", { cls: "csx-cards" }, chars.map((c) => lib.assets[c.asset] ? assetCard(ctx, lib.assets[c.asset], () => { sc.characters = L.toggleIn(chars, c.asset, false); changed(); ctx.render(); }, true)
      : h("div", { cls: "csx-fail" }, `${c.asset} is not in the library`))),
    pickOrNew(ctx, lib, "character", chars.map((c) => c.asset), (id) => { sc.characters = L.toggleIn(chars, id, true); changed(); ctx.render(); }));

  // 4. Continuity
  const ct = sc.continuity || (sc.continuity = { use: "none" });
  const ctAsset = ct.asset && lib.assets[ct.asset];
  const continuity = h("section", { cls: "csx-panel" }, h("h3", {}, "4. Carry on from the previous scene"),
    h("p", { cls: "csx-dim" }, "Uses the last frame of the previous scene's approved clip, so this scene starts where that one ended."),
    h("div", { cls: "csx-row" }, ["none", "reference", "start_frame"].map((u) => h("label", {}, h("input", { type: "radio", name: "ct-" + sc.id, checked: (ct.use || "none") === u, onchange: () => { ct.use = u; changed(); ctx.render(); } }),
      { none: " Off", reference: " As a reference image", start_frame: " As the start frame" }[u]))),
    h("div", { cls: "csx-row" }, h("button", { onclick: async () => {
      const j = await ctx.serverAction("/cs/api/scene/continuity", { scene: sc.id });
      if (j.ok) ctx.toast(`Took the last frame of ${j.scene.continuity.from_clip}`, "pass");
    } }, iconEl("image"), "Take the last frame of the previous scene"), ct.from_clip ? h("span", { cls: "csx-dim" }, `from ${ct.from_clip}`) : null),
    ctAsset ? versionStrip(ctx, ctAsset, 1) : null);

  // 5. Prompt fields
  const pf = sc.prompt_fields || (sc.prompt_fields = {});
  const prompt = h("section", { cls: "csx-panel" }, h("h3", {}, "5. Prompt fields"),
    h("p", { cls: "csx-dim" }, "The prompt is built from these fields, the episode sentences and each shot's camera and action. The same fields always give the same text."),
    h("div", { cls: "csx-row csx-row-end" }, L.PROMPT_FIELDS.map(([k, label]) => ctx.field(label, ctx.inp(pf, k, { type: "textarea", rows: 2 }), true))),
    h("div", { cls: "csx-row" }, h("button", { onclick: () => askFill(ctx, sc, false) }, iconEl("wand"), "Ask the director to fill these"),
      h("button", { cls: "csx-ghost", title: "Uses the local AI (Ollama, on this computer, free). Click only; it never starts Ollama.", onclick: () => askFill(ctx, sc, true) }, "…with the local AI")));

  // 6. Slots
  const rows = L.slotRows(sc, lib);
  const order = rows.map((x) => x.asset);
  const setOrder = async (o) => { const j = await ctx.serverAction("/cs/api/scene/slots", { scene: sc.id, ...(o ? { order: o } : {}) }); if (j.ok && j.warn?.length) ctx.toast(j.warn.join("; "), "warn"); };
  const bn = L.budgetNote(rows.length);
  const slots = h("section", { cls: "csx-panel" }, h("h3", {}, "6. Reference images, in order"),
    h("p", { cls: "csx-dim" }, "Image 1, Image 2, ... in the prompt follow this order. Place first, then objects, then characters."),
    h("div", { cls: "csx-row" }, h("button", { cls: rows.length ? "" : "csx-primary", onclick: () => setOrder(null) }, iconEl("list-ordered"), rows.length ? "Reset to the default order" : "Set the order"),
      bn ? h("span", { cls: "csx-pill csx-" + bn.level }, bn.text) : null),
    rows.length ? h("table", { cls: "csx-table" }, h("tbody", {}, rows.map((x, i) => h("tr", {},
      h("td", {}, h("b", {}, `Image ${x.slot}`)), h("td", {}, x.label), h("td", {}, x.name, h("span", { cls: "csx-dim" }, ` (${x.asset}${x.file === "face" ? ", face" : ""})`)),
      h("td", {}, h("span", { cls: "csx-pill " + (x.ok ? "csx-pass" : "csx-fail") }, x.ok ? "approved" : "not approved")),
      h("td", {}, h("button", { cls: "csx-ghost", disabled: i === 0, "aria-label": "Move up", onclick: () => setOrder(L.moveSlot(order, i, i - 1)) }, iconEl("arrow-up", 14)),
        h("button", { cls: "csx-ghost", disabled: i === rows.length - 1, "aria-label": "Move down", onclick: () => setOrder(L.moveSlot(order, i, i + 1)) }, iconEl("arrow-down", 14))))))) : null);

  // 7. Clips
  const clips = h("section", { cls: "csx-panel" }, h("h3", {}, "7. Clips"),
    h("p", { cls: "csx-dim" }, "Each shot of this scene is one clip. Dry run shows exactly what would be sent to H3; nothing is queued."),
    shots.length ? h("table", { cls: "csx-table" }, h("tbody", {}, shots.map((s) => h("tr", {},
      h("td", {}, h("b", {}, s.id)), h("td", {}, s.title || ""), h("td", {}, `${s.length_s} s`), h("td", { cls: "csx-dim" }, [s.size, s.angle, s.move].filter(Boolean).join(" · ")),
      h("td", { cls: "csx-dim" }, takesLine(s)),
      h("td", {}, h("button", { onclick: () => dryRun(ctx, sc, s) }, iconEl("eye"), "Dry run"),
        h("button", { onclick: () => queueClip(ctx, sc, s) }, iconEl("clapperboard"), "Queue…")))))) : h("div", { cls: "csx-dim" }, "No shots in this scene yet: plan them in Plan shots."),
    h("div", { cls: "csx-row" }, h("span", { cls: "csx-dim" }, "Sound of the clips:"),
      ["keep_ambience", "mute"].map((v) => h("label", {}, h("input", { type: "radio", name: "clip-audio", checked: (p.settings.clip_audio || "keep_ambience") === v,
        onchange: () => { p.settings.clip_audio = v; ctx.dirty(); } }), v === "mute" ? " Silent (sound added in the edit)" : " Keep H3's ambient sound")),
      h("span", { cls: "csx-dim" }, "· made takes are checked and approved in Check.")));

  main.append(header, place, objects, characters, continuity, prompt, slots, clips);
}

// ---------------------------------------------------------------- asset cards
function assetCard(ctx, a, onRemove, isChar) {
  const { h } = ctx;
  const card = h("div", { cls: "csx-panel csx-asset" },
    h("div", { cls: "csx-row" }, h("b", {}, a.name), h("span", { cls: "csx-dim" }, a.id),
      h("span", { cls: "csx-pill " + (a.status === "approved" ? "csx-pass" : a.status === "rejected" ? "csx-fail" : "csx-warn") }, L.STATUS_LABEL[a.status] || a.status),
      a.locked ? h("span", { cls: "csx-pill csx-pass" }, iconEl("lock", 12), " locked") : null,
      h("span", { cls: "csx-spacer" }),
      onRemove ? h("button", { cls: "csx-ghost", title: "Take out of this scene (the image stays in the library)", onclick: onRemove }, iconEl("x", 14), "Not in this scene") : null),
    versionStrip(ctx, a, 3),
    h("div", { cls: "csx-row" }, uploadButton(ctx, a.id),
      h("button", { onclick: () => makeImage(ctx, a) }, iconEl("wand"), "Make image (in-house)…"),
      h("button", { disabled: true, title: API_NOTE }, iconEl("cloud"), "Generate (API)"),
      a.approved_version ? h("button", { onclick: async () => {
        const lock = !a.locked;
        if (!(await ctx.confirmBox(lock ? "Lock" : "Unlock", lock ? `Lock ${a.id} on version ${a.approved_version}? A locked image is never replaced; new versions are kept beside it.` : `Unlock ${a.id}? Then another version can be approved.`, lock ? "Lock" : "Unlock"))) return;
        await ctx.serverAction("/cs/api/library/lock", { id: a.id, locked: lock });
      } }, iconEl(a.locked ? "lock-open" : "lock"), a.locked ? "Unlock" : "Lock") : null),
    isChar ? descriptionsEditor(ctx, a) : a.type === "object" ? objectDescription(ctx, a) : null);
  return card;
}

function versionStrip(ctx, a, n) {
  const { h } = ctx;
  const vs = (a.versions || []).slice(-n);
  if (!vs.length) return h("div", { cls: "csx-dim" }, "No image yet.");
  return h("div", { cls: "csx-row csx-slots" }, vs.map((v) => h("div", { cls: "csx-slot" },
    h("div", { cls: "csx-slot-label" }, `v${v.version} · ${v.source} · ${v.width}×${v.height} · ${v.status}${a.approved_version === v.version ? " (in use)" : ""}`),
    h("img", { src: ctx.fileSrc(v.file, 240), alt: `${a.name} version ${v.version}` }),
    L.checkLines(v).map((t) => h("div", { cls: /^Blocked/.test(t) ? "csx-fail" : "csx-dim" }, t)),
    a.type === "continuity" ? null : h("div", { cls: "csx-row" },
      v.status !== "approved" ? h("button", { disabled: a.locked, title: a.locked ? "Unlock first" : "", onclick: async () => {
        if (!(await ctx.confirmBox("Approve", `Use version ${v.version} of ${a.id}? Only approved images go into a video run. The other versions are kept.`, "Approve"))) return;
        await ctx.serverAction("/cs/api/library/status", { id: a.id, version: v.version, status: "approved" });
      } }, iconEl("check", 14), "Approve") : null,
      v.status !== "rejected" ? h("button", { cls: "csx-ghost", disabled: a.locked && a.approved_version === v.version, onclick: async () => {
        await ctx.serverAction("/cs/api/library/status", { id: a.id, version: v.version, status: "rejected" });
      } }, "Reject") : null))));
}

function uploadButton(ctx, id) {
  const { h } = ctx;
  const f = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp", style: { display: "none" }, onchange: async () => {
    const file = f.files[0]; if (!file) return;
    if (file.size > 30 * 1024 * 1024) return ctx.toast("Images up to 30 MB", "warn");
    const j = await ctx.serverAction("/cs/api/library/upload", { id, filename: file.name, data: await readFile(file) });
    if (j.ok) ctx.toast(`Added as version ${j.version.version} (draft). Approve it to use it.`, "pass");
  } });
  return h("span", {}, f, h("button", { onclick: () => f.click() }, iconEl("upload"), "Upload"));
}

function descriptionsEditor(ctx, a) {
  const { h } = ctx;
  const d = { ...(a.descriptions || {}) };
  const tas = L.FRAMINGS.map((fr) => { const t = h("textarea", { rows: 2, placeholder: fr === "FULL" ? "needed: how the full figure looks" : "optional; the FULL sentence is used when empty" }); t.value = d[fr] || ""; t.oninput = () => (d[fr] = t.value); return ctx.field(fr, t, true); });
  return h("details", {}, h("summary", {}, "Description sentences"), h("div", { cls: "csx-row csx-row-end" }, tas),
    h("button", { onclick: async () => { const j = await ctx.serverAction("/cs/api/library/asset", { id: a.id, fields: { descriptions: d } }); if (j.ok) ctx.toast("Saved", "pass", 1500); } }, iconEl("save"), "Save sentences"));
}

function objectDescription(ctx, a) {
  const { h } = ctx;
  const t = h("input", { value: a.description || "", placeholder: "a small clay oil lamp with one wick", style: { flex: 1 } });
  return h("div", { cls: "csx-row" }, t, h("button", { onclick: async () => { const j = await ctx.serverAction("/cs/api/library/asset", { id: a.id, fields: { description: t.value } }); if (j.ok) ctx.toast("Saved", "pass", 1500); } }, "Save"));
}

function pickOrNew(ctx, lib, type, have, add) {
  const { h } = ctx;
  const free = L.assetsOf(lib, type).filter((a) => !have.includes(a.id));
  const s = h("select", {}, h("option", { value: "" }, free.length ? `Pick a ${type} from the library` : `No other ${type}s in the library`), free.map((a) => h("option", { value: a.id }, `${a.name} (${a.id})`)));
  return h("div", { cls: "csx-row" }, s, h("button", { disabled: !free.length, onclick: () => s.value && add(s.value) }, iconEl("plus"), "Add"),
    h("span", { cls: "csx-dim" }, "or"), h("button", { onclick: async () => {
      const name = await ctx.promptBox(`New ${type}`, `Name (for example ${type === "object" ? "clay lamp" : "Anjana"}):`);
      if (!name) return;
      const j = await ctx.serverAction("/cs/api/library/asset", { create: true, type, name, id: L.suggestId(type, name) });
      if (j.ok) { add(j.asset.id); ctx.toast(`${j.asset.id} added. Upload its image, then approve it.`, "pass"); }
    } }, iconEl("plus"), `New ${type}`));
}

function newAssetButtons(ctx, type, name, fields) {
  const { h } = ctx;
  return h("div", { cls: "csx-row" }, h("span", { cls: "csx-dim" }, "No plate for this place and light yet."),
    h("button", { cls: "csx-primary", onclick: async () => {
      const j = await ctx.serverAction("/cs/api/library/asset", { create: true, type, name, id: L.suggestId(type, name), fields });
      if (j.ok) ctx.toast(`${j.asset.id} added. Upload its image, then approve it.`, "pass");
    } }, iconEl("plus"), "Add the plate"));
}

// ---------------------------------------------------------------- milestone 6: script to scenes, scene count, split / merge
function changeList(h, j) {
  return h("ul", {}, (j.changes || []).map((c) => h("li", { cls: /another place|locked/.test(c) ? "csx-warn" : "" }, c)),
    (j.shots_moved || []).length ? h("li", { cls: "csx-dim" }, `shots moved: ${j.shots_moved.join(", ")}`) : null);
}

async function previewApply(ctx, url, body, title) {
  const { h, S } = ctx;
  if (S.dirty && !(await ctx.save({ quiet: true }))) return;
  const j = await ctx.POST(url, { name: S.name, ...body });
  if (!j.ok) return ctx.toast(j.error, "fail", 9000);
  const go = await ctx.modal(title, h("div", {}, h("p", { cls: "csx-dim" }, "A backup is made first. Takes and approved images are never touched."), changeList(h, j)),
    [["Cancel", false], ["Apply", true, "csx-primary"]]);
  if (!go) return;
  const r = await ctx.serverAction(url, { ...body, apply: true });
  if (r.ok) ctx.toast("Done. Undo with Reload from a backup if needed.", "pass");
}

function changeCount(ctx, n) { return previewApply(ctx, "/cs/api/scenes/resize", { n }, `Change to ${n} scene${n === 1 ? "" : "s"}`); }

function sceneOp(ctx, op, sc) {
  const t = { split: `Split scene ${sc.id}`, merge: `Merge scene ${sc.id} with the next one`, delete: `Delete scene ${sc.id}` }[op];
  return previewApply(ctx, `/cs/api/scenes/${op}`, { scene: sc.id }, t);
}

function scriptPanel(ctx, open) {
  const { h, S } = ctx;
  const ta = h("textarea", { rows: 8, placeholder: "INT. ANJANA'S CAVE - NIGHT\n\nThe storm rages outside. Anjana sits by the clay lamp...\n\nEXT. CAVE LEDGE - FIRST LIGHT\n\n...", style: { width: "100%" } });
  const mode = h("select", {}, h("option", { value: "append" }, "Add after the current scenes"), h("option", { value: "replace" }, "Replace the scenes (only before any takes)"));
  const go = async () => {
    if (!ta.value.trim()) return ctx.toast("Paste the script first", "info");
    if (S.dirty && !(await ctx.save({ quiet: true }))) return;
    const j = await ctx.POST("/cs/api/scenes/from_script", { name: S.name, script: ta.value, mode: mode.value });
    if (!j.ok) return ctx.toast(j.error, "fail", 9000);
    const pv = j.preview;
    const body = h("div", {},
      h("p", { cls: "csx-dim" }, `${pv.scenes.length} scenes · about ${pv.total_s} s · nothing is saved until you press Apply (a backup is made first).`),
      h("table", { cls: "csx-table" }, h("tbody", {}, pv.scenes.map((s) => h("tr", {}, h("td", {}, h("b", {}, s.id)), h("td", {}, s.title),
        h("td", { cls: "csx-dim" }, `${s.location} · ${s.light || "light?"}`), h("td", {}, s.characters.map((c) => c.name).join(", ")),
        h("td", { cls: "csx-dim" }, s.objects.map((o) => o.name).join(", ")), h("td", { cls: "csx-dim" }, `${s.est_s} s`))))),
      h("h4", {}, "Images the scenes need"),
      h("ul", {}, pv.assets.map((a) => h("li", { cls: a.approved ? "" : "csx-dim" }, `${a.type} ${a.id} (${a.name}): `,
        a.approved ? h("span", { cls: "csx-pass" }, "approved in the library") : a.exists ? "in the library, not approved yet" : "new placeholder (to make or upload)"))));
    if (!(await ctx.modal("Scenes from the script", body, [["Cancel", false], ["Apply", true, "csx-primary"]]))) return;
    const r = await ctx.serverAction("/cs/api/scenes/from_script", { script: ta.value, mode: mode.value, apply: true });
    if (r.ok) ctx.toast(`Added ${r.scenes.length} scenes and ${r.placeholders.length} image placeholders.`, "pass", 6000);
  };
  return h("details", { cls: "csx-panel", open: open || null }, h("summary", {}, h("b", {}, "Script to scenes"), h("span", { cls: "csx-dim" }, " · paste the whole script; INT./EXT. headings start scenes")),
    ta, h("div", { cls: "csx-row" }, mode, h("button", { cls: "csx-primary", onclick: go }, iconEl("wand"), "Preview the scenes")));
}

// ---------------------------------------------------------------- milestone 7: director packages in and out
function packagePanel(ctx) {
  const { h, S } = ctx;
  const path = h("input", { placeholder: "C:\\AI\\Hanuman\\series_v1\\production\\ep01_v3.episode.json", style: { flex: 1 }, value: localStorage.getItem("csx.pkgpath") || "" });
  const trust = h("input", { type: "checkbox", checked: true });
  const go = async () => {
    const pth = path.value.trim().replace(/^"|"$/g, "");
    if (!pth) return ctx.toast("Paste the full path of the .episode.json file", "info");
    try { localStorage.setItem("csx.pkgpath", pth); } catch {}
    if (S.dirty && !(await ctx.save({ quiet: true }))) return;
    const j = await ctx.POST("/cs/api/package/import", { name: S.name, path: pth });
    if (!j.ok) return ctx.toast(j.error, "fail", 9000);
    const v = j.preview, r = v.report;
    const li = (label, arr, cls) => arr.length ? h("li", { cls: cls || "" }, `${label} (${arr.length}): ${arr.slice(0, 12).join(", ")}${arr.length > 12 ? " …" : ""}`) : null;
    const body = h("div", {},
      h("p", {}, `${(v.package || {}).title || ""} · ${v.clips} clips · ${r.runtime_s} s · ${v.scenes.length} scenes · ${v.assets} images`),
      h("ul", {}, li("new clips", r.clips_new), li("updated clips (takes, approvals and your own prompt edits are kept)", r.clips_updated),
        li("takes may be out of date (the shots changed)", r.takes_maybe_stale, "csx-warn"), li("images found next to the package", r.images_found),
        li("images not found (stay 'needs an image')", r.images_missing, "csx-dim"), li("rules broken", r.rule_breaks, "csx-warn"),
        li("prompts that differ from the package", r.prompt_diffs, "csx-warn")),
      r.prompt_diffs.length ? null : h("p", { cls: "csx-pass" }, "Every clip's prompt matches the package's compiled prompt."),
      h("label", { cls: "csx-dim" }, trust, " Images the package marks approved arrive approved (otherwise as drafts)"),
      h("p", { cls: "csx-dim" }, "Nothing is saved until you press Import. A backup is made first. Nothing is generated."));
    if (!(await ctx.modal("Import the director package", body, [["Cancel", false], ["Import", true, "csx-primary"]]))) return;
    const a = await ctx.serverAction("/cs/api/package/import", { path: pth, apply: true, trust_approval: trust.checked });
    if (a.ok) ctx.toast(`Imported ${a.clips} clips; ${a.images_imported.length} images copied in.`, "pass", 7000);
  };
  const exp = async () => {
    if (S.dirty && !(await ctx.save({ quiet: true }))) return;
    const j = await ctx.POST("/cs/api/package/export", { name: S.name });
    if (j.ok) ctx.toast(`Saved ${j.status} and ${j.narration} (${j.lines} narration lines)`, "pass", 9000); else ctx.toast(j.error, "fail");
  };
  return h("details", { cls: "csx-panel" }, h("summary", {}, h("b", {}, "Director package"), h("span", { cls: "csx-dim" }, " · import an .episode.json; export the status and the narration cue sheet")),
    h("div", { cls: "csx-row" }, path, h("button", { cls: "csx-primary", onclick: go }, iconEl("upload"), "Preview import")),
    h("div", { cls: "csx-row" }, h("button", { onclick: exp }, iconEl("save"), "Status for the director"), h("span", { cls: "csx-dim" }, "writes <episode>.status.json and <episode>.narration.csv to the output folder")));
}

async function askFill(ctx, sc, useAi) {
  const { h, S } = ctx;
  if (S.dirty && !(await ctx.save({ quiet: true }))) return;
  if (useAi) ctx.toast("Asking the local AI… (up to two minutes)", "info", 4000);
  const j = await ctx.POST("/cs/api/scene/fill", { name: S.name, scene: sc.id, use_ai: useAi });
  if (!j.ok) return ctx.toast(j.error, "fail", 9000);
  const pf = sc.prompt_fields || (sc.prompt_fields = {});
  const src = j.ai || j.rule;
  const pick = {};
  const rows = L.PROMPT_FIELDS.filter(([k]) => src[k] || j.rule[k]).map(([k, label]) => {
    const v = src[k] || j.rule[k];
    pick[k] = { on: !pf[k], v };
    return h("tr", {}, h("td", {}, h("input", { type: "checkbox", checked: pick[k].on, onchange: (e) => (pick[k].on = e.target.checked) })),
      h("td", {}, h("b", {}, label.split(" (")[0])), h("td", {}, v), h("td", { cls: "csx-dim" }, pf[k] ? `now: ${pf[k]}` : "now empty"));
  });
  if (!rows.length) return ctx.toast(j.note || "The script gives nothing to fill these with.", "info", 6000);
  const ok = await ctx.modal(`Director's proposals · scene ${sc.id}`, h("div", {}, j.note ? h("p", { cls: "csx-warn" }, j.note) : null,
    h("p", { cls: "csx-dim" }, j.ai ? "From the local AI. Tick what to keep; filled fields are not ticked." : "From the script lines (rules). Tick what to keep; filled fields are not ticked."),
    h("table", { cls: "csx-table" }, h("tbody", {}, rows))), [["Cancel", false], ["Keep ticked", true, "csx-primary"]]);
  if (!ok) return;
  ctx.record && ctx.record("before director fill");
  for (const [k, x] of Object.entries(pick)) if (x.on) pf[k] = x.v;
  ctx.dirty(); ctx.render();
}

function takesLine(s) {
  const t = s.takes || [];
  if (!t.length) return "no takes";
  const last = t[t.length - 1];
  return `${t.length} take${t.length === 1 ? "" : "s"} · last ${last.id}: ${last.status}${last.mode ? " (" + last.mode.replace("_", " ") + ")" : ""}`;
}

// ---------------------------------------------------------------- queue ONE clip on the local H3 (QUEUE confirm, no retries)
async function queueClip(ctx, sc, shot) {
  const { h, S } = ctx;
  if (S.dirty && !(await ctx.save({ quiet: true }))) return;
  const q = await ctx.modal(`Queue ${shot.id}`, h("div", {}, h("p", {}, "Which quality?"),
    h("p", { cls: "csx-dim" }, "Draft is quick (about 3 minutes); final takes much longer. Start with a draft.")),
    [["Cancel", null], ["Final", "final"], ["Draft", "draft", "csx-primary"]]);
  if (!q) return;
  const j = await ctx.POST("/cs/api/scene/clip_graph", { name: S.name, scene: sc.id, shot: shot.id, quality: q });
  if (!j.ok) return ctx.toast(j.error, "fail", 9000);
  const c = j.card;
  const val = c.validation;
  const lines = [
    `RUN CARD (nothing has been queued)`,
    `Shot ${c.shot} · scene ${c.scene} · ${c.quality} · ${c.mode === "reference" ? "REFERENCE mode (no first frame)" : "FIRST-FRAME mode (no reference images)"}`,
    `Model: ${c.model} · ${c.frames} frames ≈ ${c.seconds} s · seed ${c.seed} · sound: ${c.audio === "mute" ? "silent" : "H3 ambience"}`,
    `Cost: ${c.cost}${c.est_minutes ? ` · about ${c.est_minutes} min` : ""}`,
    c.mode === "reference" ? `Images: ${c.images.map((i) => `<Picture ${i.slot}> ${i.asset} v${i.version}`).join(", ")}` : `Start frame: ${c.start_frame}`,
    val ? `ComfyUI check of the graph: ${val.valid ? "valid" : "NOT valid: " + JSON.stringify(val.error).slice(0, 200)}` : "",
    ...(c.checks || []).map((x) => `${x.level === "block" ? "BLOCKED" : "note"}: ${x.text}`),
    "", "Prompt as sent:", c.prompt];
  if (c.blocked.length || (val && !val.valid)) {
    await ctx.modal(`Not ready: ${shot.id}`, h("pre", { cls: "csx-card" }, lines.join("\n")), [["Close", true]]);
    return;
  }
  if (!(await ctx.confirmBox(`Queue ${shot.id}`, lines.join("\n") + "\n\nOne run. Nothing retries. Queue it?", "Queue"))) return;
  const r = await ctx.serverAction("/cs/api/scene/queue_clip", { scene: sc.id, shot: shot.id, quality: q, confirm: "QUEUE", client_id: ctx.clientId });
  if (r.ok) ctx.toast(`${shot.id} queued as take ${r.take} (${r.mode}). Refresh takes in Animate or Check when it has finished.`, "pass", 7000);
}

// ---------------------------------------------------------------- dry run
async function dryRun(ctx, sc, shot) {
  const { h } = ctx;
  if (ctx.S.dirty && !(await ctx.save({ quiet: true }))) return;
  const j = await ctx.POST("/cs/api/scene/compile", { name: ctx.S.name, scene: sc.id, shot: shot.id });
  if (!j.ok) return ctx.toast(j.error, "fail", 9000);
  const checks = j.checks || [];
  await ctx.modal(`Dry run · ${shot.id}`, h("div", {},
    h("div", { cls: "csx-row" }, h("span", { cls: "csx-pill " + (j.ready ? "csx-pass" : "csx-fail") }, j.ready ? "ready to send" : "blocked"),
      h("span", { cls: "csx-dim" }, `${j.images} images · ${j.chars} characters · nothing was queued`)),
    checks.length ? h("ul", {}, checks.map((c) => h("li", { cls: c.level === "block" ? "csx-fail" : "csx-dim" }, c.text))) : null,
    h("pre", { cls: "csx-card" }, j.text),
    h("details", {}, h("summary", {}, "As sent to the local H3 (images named <Picture N>)"), h("pre", { cls: "csx-card" }, j.local_text))),
    [["Close", true]]);
}
