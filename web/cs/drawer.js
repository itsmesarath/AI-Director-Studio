// Shot drawer: edit one shot with plain-language hints. Edits stay in memory until Save (or autosave).
// The run card preview is read-only; queuing stays in the Animate step behind its confirm dialog.
import { iconEl } from "./icons.js";
import { fnInfo, fmtLen } from "./board.js";
import { shotChips } from "./outline.js";
import { drawerAudio } from "./sound.js";
import { lookPreview, autoApertureLabel, LOOK_DEFAULTS } from "./prompting_logic.js";
import * as DL from "./director_logic.js";
import { lintIndex } from "./layout.js";

// v7: the director's "Fill blanks" suggestions survive a drawer redraw (one list per shot, in memory only)
const FILL = {};
const FILL_LABEL = { function: "Story job", job: "Changes", size: "Shot size", angle: "Camera height", move: "Camera move", move_reason: "Why the camera moves",
  beat: "Beat", emotion: "Feeling", eye_trace: "Where the eye goes", aperture: "Depth of field" };
function fillList(vocab, field) {
  return { function: vocab.functions, job: vocab.jobs, size: vocab.sizes, angle: vocab.angles, move: (vocab.moves || []).filter((o) => o.value !== "custom"), aperture: vocab.prompting?.apertures }[field] || null;
}
function directorFill(h, ctx, s, host) {
  const { S, vocab } = ctx;
  const st = FILL[s.id] || null;
  const useAI = h("input", { type: "checkbox", "aria-label": "Use the local AI for blanks" });
  const msg = h("div", { cls: "csx-dim csx-small", role: "status" }, "");
  const reopen = () => openDrawer(host, ctx, s);
  const go = h("button", { onclick: async () => {
    go.disabled = true; msg.textContent = useAI.checked ? "The director is thinking with the local AI..." : "The director is looking at the blanks...";
    const j = await ctx.POST("/cs/api/director/fill", { name: S.name, project: S.p, shot: s.id, use_ai: useAI.checked });
    go.disabled = false;
    if (!j.ok) { msg.textContent = j.error || "The director could not fill this shot."; return; }
    FILL[s.id] = { sugs: j.suggestions.map((x) => ({ ...x, state: "new", rec: null })) };
    if (!j.suggestions.length) { msg.textContent = "Nothing is Not set on this shot. The director never changes fields you set."; return; }
    reopen();
  } }, iconEl("wand", 14), "Fill blanks with the director");
  const label = (x) => { const l = fillList(vocab, x.field); return l ? (l.find((o) => o.value === x.value)?.label || x.value) : x.value; };
  const cards = st ? st.sugs.map((x, i) => h("div", { cls: `csx-dcard csx-dcard-sm csx-d-${x.state}`, "data-field": x.field },
    h("div", { cls: "csx-row" }, h("b", {}, FILL_LABEL[x.field] || x.field), h("span", { cls: "csx-spacer" }), h("span", { cls: `csx-dstate csx-dstate-${x.state}` }, x.state === "kept" ? "Kept" : "Suggested")),
    h("div", {}, label(x)), h("div", { cls: "csx-dwhy" }, h("b", {}, "Why: "), x.why),
    h("div", { cls: "csx-row csx-dbtns" },
      h("button", { cls: "csx-dbtn", disabled: x.state === "kept", onclick: () => { ctx.record && ctx.record(); const rec = DL.applyFill(s, x); if (!rec) { msg.textContent = "That field is set now, so the director leaves it."; return; } x.rec = rec; x.state = "kept"; ctx.record && ctx.record(`director: ${FILL_LABEL[x.field]}`); ctx.dirty(); reopen(); } }, iconEl("check", 14), "Keep"),
      h("button", { cls: "csx-dbtn", disabled: x.state === "kept", onclick: async () => { const v = ctx.promptBox ? await ctx.promptBox(FILL_LABEL[x.field], "Your value:", x.value) : window.prompt(`${FILL_LABEL[x.field]}:`, x.value); if (v === null || v === undefined) return; const l = fillList(vocab, x.field); if (l && !l.some((o) => o.value === v)) { msg.textContent = "Pick one of the listed values."; return; } x.value = v; x.why = "Your edit."; reopen(); } }, iconEl("pencil", 14), "Edit"),
      h("button", { cls: "csx-dbtn", disabled: x.state === "kept" || !fillList(vocab, x.field), onclick: () => { const l = fillList(vocab, x.field).map((o) => o.value).filter(Boolean); x.value = l[(l.indexOf(x.value) + 1) % l.length]; x.why = "Another option from the list."; reopen(); } }, iconEl("wand", 14), "Other idea"),
      h("span", { cls: "csx-spacer" }),
      h("button", { cls: "csx-dbtn", disabled: x.state !== "kept", onclick: () => { ctx.record && ctx.record(); DL.undoFill(s, x.rec); x.rec = null; x.state = "new"; ctx.record && ctx.record(`undo director: ${FILL_LABEL[x.field]}`); ctx.dirty(); reopen(); } }, iconEl("rotate-ccw", 14), "Undo")))) : [];
  return h("div", { cls: "csx-dfill" },
    h("div", { cls: "csx-row" }, go, h("label", { cls: "csx-row csx-dim" }, useAI, "local AI"), st ? h("button", { cls: "csx-ghost", onclick: () => { delete FILL[s.id]; reopen(); } }, "Hide") : null),
    h("div", { cls: "csx-dim csx-small" }, "Only fields that are Not set get a suggestion. Fields you set are never changed."),
    msg, cards);
}

function pick(h, obj, key, list, opts = {}) {
  const el = h("select", { "aria-label": opts.label || key },
    opts.blank !== false ? h("option", { value: "" }, opts.blankLabel || "Not set") : null,
    (list || []).map((o) => (typeof o === "string" ? h("option", { value: o, selected: obj[key] === o }, o || "Not set") : h("option", { value: o.value, selected: obj[key] === o.value }, o.label))));
  el.value = obj[key] ?? opts.initial ?? "";
  el.addEventListener("change", () => { obj[key] = el.value; opts.after && opts.after(el.value); });
  return el;
}

export function openDrawer(host, ctx, shot) {
  const { h, S, vocab } = ctx;
  host.querySelector(".csx-drawer")?.remove();
  const s = shot;
  const p = S.p;
  const changed = () => { ctx.dirty(); ctx.refresh(); };
  const hint = (list, v) => (list || []).find((o) => o.value === v)?.hint || "";
  const hintEl = (txt) => h("span", { cls: "csx-hint" }, txt);
  const f = fnInfo(vocab, s.function);

  const sizeHint = hintEl(hint(vocab.sizes, s.size));
  const angleHint = hintEl(hint(vocab.angles, s.angle));
  const moveHint = hintEl(hint(vocab.moves, s.move));
  const fnHint = hintEl(f ? f.question : "What does this shot do in the story?");
  const mirror = h("div", { cls: "csx-dim" }, "");
  const lookSec = lookSection(h, ctx, s, changed);

  const lints = (ctx.lints[s.id]?.items || []);
  const lintList = lints.length ? h("ul", { cls: "csx-lintlist" }, lints.map((i) => h("li", {},
    iconEl(i.severity === "info" ? "info" : "triangle-alert", 15),
    h("div", {}, h("div", { cls: i.severity === "info" ? "" : "csx-warn" }, i.message), i.fix ? h("div", { cls: "csx-dim" }, i.fix) : null),
    i.fixable ? h("button", { cls: "csx-dbtn csx-fixbtn", title: "The director fixes this by its rules. One Undo step.", onclick: async (e) => {
      e.currentTarget.disabled = true;
      const j = await ctx.POST("/cs/api/director/fix", { name: S.name, project: S.p, shot: s.id, rule: i.rule });
      if (!j.ok || !(j.changes || []).length) { ctx.toast && ctx.toast(j.error || "Nothing the director can fix here by itself. Change it by hand.", "warn"); return; }
      ctx.record && ctx.record(); DL.applyChanges(S.p, j.changes); ctx.record && ctx.record(`director fix: ${s.id}`);
      ctx.toast && ctx.toast("Fixed: " + ((j.fixed || []).join("; ") || "done") + ". Undo takes it back.", "pass");
      ctx.dirty();
      const l = await ctx.POST("/cs/api/lint", { name: S.name, project: S.p }); // show the shot as it is now: fresh notes, fresh fields
      if (l.ok) { S.lints = l.items || []; ctx.lints = lintIndex(S.lints); }
      ctx.refresh && ctx.refresh();
      openDrawer(host, ctx, s);
    } }, iconEl("check", 14), "Fix") : null))) : h("div", { cls: "csx-dim" }, "No continuity notes for this shot.");

  const models = p.settings?.models || [];
  const m = models.find((x) => x.id === (s.model || p.default_model)) || {};
  const card = h("pre", { cls: "csx-card csx-small", hidden: true }, "");
  const showCard = h("button", { onclick: async () => {
    card.hidden = false; card.textContent = "Building the run card...";
    const j = await ctx.POST("/cs/api/run_card", { name: S.name, project: S.p, shot: s.id });
    card.textContent = j.ok ? j.card : (j.error || "Could not build the run card.");
  } }, iconEl("clipboard-check"), "Show run card");

  const chips = shotChips(ctx, s, { place: true, side: true });
  const body = h("div", { cls: "csx-drawer-body" },
    chips.length ? h("div", { cls: "csx-chiprow", "aria-label": "Who, where and camera" }, chips) : null,
    ctx.POST ? directorFill(h, ctx, s, host) : null,
    ctx.field("Title", ctx.inp(s, "title", { after: changed }), true),
    ctx.field("What happens (this shot only)", ctx.inp(s, "action", { type: "textarea", rows: 4, after: changed }), true),
    h("div", { cls: "csx-drawer-grid" },
      ctx.field("Story job", pick(h, s, "function", vocab.functions, { label: "Story job", after: (v) => { const x = fnInfo(vocab, v); fnHint.textContent = x ? x.question : ""; changed(); } })),
      ctx.field("Changes", pick(h, s, "job", vocab.jobs, { label: "What it changes", after: changed })),
      h("div", { style: { gridColumn: "1 / -1", marginTop: "-8px", marginBottom: "12px" } }, fnHint),
      ctx.field("Shot size", pick(h, s, "size", vocab.sizes, { label: "Shot size", after: (v) => {
        sizeHint.textContent = hint(vocab.sizes, v);
        const x = vocab.sizes.find((o) => o.value === v); if (x) { s.framing = x.phrase; mirror.textContent = `Prompt framing is now "${x.phrase}".`; }
        lookSec && lookSec.update(); changed(); } }), false),
      ctx.field("Camera height", pick(h, s, "angle", vocab.angles, { label: "Camera height", after: (v) => { angleHint.textContent = hint(vocab.angles, v); changed(); } })),
      h("div", { style: { gridColumn: "1 / 2", marginTop: "-8px", marginBottom: "12px" } }, sizeHint),
      h("div", { style: { gridColumn: "2 / 3", marginTop: "-8px", marginBottom: "12px" } }, angleHint),
      ctx.field("Camera move (one)", pick(h, s, "move", vocab.moves, { label: "Camera move", after: (v) => {
        moveHint.textContent = hint(vocab.moves, v);
        const x = vocab.moves.find((o) => o.value === v); if (x && v !== "custom") { s.camera_move = x.phrase; mirror.textContent = `Prompt camera line is now "${x.phrase}".`; }
        changed(); } })),
      ctx.field("Length in seconds", ctx.inp(s, "length_s", { type: "number", step: 0.1, after: changed })),
      h("div", { style: { gridColumn: "1 / -1", marginTop: "-8px", marginBottom: "12px" } }, moveHint),
    ),
    ctx.field("Why the camera moves", ctx.inp(s, "move_reason", { placeholder: "For example: we move closer as he notices it", after: changed }), true),
    mirror,
    lookSec ? lookSec.el : null,
    h("div", { cls: "csx-section-title" }, "Continuity"),
    h("div", { cls: "csx-drawer-grid" },
      ctx.field("Looks toward", pick(h, s, "gaze", (vocab.gazes || []).filter(Boolean).map((g) => ({ value: g, label: g.replace(/_/g, " ") })), { label: "Looks toward", after: changed })),
      ctx.field("Moves across the frame", pick(h, s, "screen_direction", (vocab.screen_directions || []).filter(Boolean).map((g) => ({ value: g, label: g.replace(/_/g, " ").replace("l to r", "left to right").replace("r to l", "right to left") })), { label: "Moves across the frame", after: changed })),
      ctx.field("Cut to the next shot", pick(h, s, "cut", (vocab.cuts || []).map((c) => ({ value: c, label: c })), { label: "Cut", blank: false, after: changed })),
      ctx.field("Camera spot", pick(h, s, "standpoint", Object.keys((p.world || []).find((w) => w.id === s.location)?.standpoints || {}).map((k) => ({ value: k, label: k })), { label: "Camera spot", after: changed }))),
    h("label", { cls: "csx-row" }, ctx.inp(s, "crosses_line_ok", { type: "bool", after: changed }), "This shot crosses the line on purpose"),
    ctx.serverAction ? drawerAudio(ctx, s, changed) : null,
    h("div", { cls: "csx-section-title" }, "Notes"),
    lintList,
    h("div", { cls: "csx-section-title" }, "Run card"),
    h("div", { cls: "csx-dim" }, `${m.label || m.id || "No model"} · ${fmtLen(s.length_s)} s planned. Reading the card is free; runs start only from Animate.`),
    h("div", { cls: "csx-row" }, showCard, h("button", { onclick: () => ctx.goto("animate", s.id) }, iconEl("arrow-right"), "Open in Animate")),
    card);

  const dr = h("aside", { cls: "csx-drawer csx-enter", role: "dialog", "aria-label": `Edit ${s.id}` },
    h("div", { cls: "csx-drawer-head" },
      f ? h("span", { cls: "csx-badge", style: { background: f.colour } }, f.badge) : null,
      h("h3", {}, `${s.id}`), h("span", { cls: "csx-dim" }, s.title || ""),
      h("span", { cls: "csx-spacer" }),
      h("button", { cls: "csx-icon-btn csx-ghost", "aria-label": "Close", title: "Close (Esc)", onclick: () => close() }, iconEl("x"))),
    body);
  const close = () => { dr.remove(); ctx.onClose && ctx.onClose(); };
  dr.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } });
  host.append(dr);
  requestAnimationFrame(() => dr.classList.remove("csx-enter"));
  return dr;
}

// "Look" section: depth of field (aperture), atmosphere + backlight, light preset, and a read-only prompt helper.
function lookSection(h, ctx, s, changed) {
  const D = ctx.vocab && ctx.vocab.prompting;
  if (!D) return null;
  // shots from before v6 show "Off" until a setting is picked (their prompts stay exactly as they were)
  const view = () => ({ ...LOOK_DEFAULTS, aperture: "off", ...s });
  const apHint = h("span", { cls: "csx-hint" }, "");
  const atmHint = h("span", { cls: "csx-hint" }, "");
  const adds = h("div", { cls: "csx-dim csx-look-adds", role: "status" }, "");
  const update = () => {
    const v = view();
    const ap = D.apertures.find((o) => o.value === v.aperture);
    apHint.textContent = v.aperture === "auto" ? autoApertureLabel(D, v) + "." : (ap?.hint || "");
    atmHint.textContent = D.atmospheres.find((o) => o.value === v.atmosphere)?.hint || "";
    const t = lookPreview(D, v);
    adds.textContent = t ? `Adds to the prompt: "${t}".` : "Adds nothing to the prompt.";
  };
  const after = () => { update(); changed(); };
  const back = h("input", { type: "checkbox", checked: !!s.backlight, "aria-label": "Light from behind" });
  back.addEventListener("change", () => { s.backlight = back.checked; after(); });
  const out = h("pre", { cls: "csx-prompt-helper csx-small", hidden: true }, "");
  const target = h("select", { "aria-label": "Prompt for" }, Object.entries(D.orders || {}).map(([k, v]) => h("option", { value: k }, v)));
  let last = null;
  const show = () => {
    if (!last) return;
    out.textContent = (last.prompts[target.value] || "") + ((last.look.notes || []).length ? "\n\nNotes:\n- " + last.look.notes.join("\n- ") : "");
  };
  target.addEventListener("change", show);
  const helper = h("button", { onclick: async () => {
    out.hidden = false; out.textContent = "Putting the prompt together...";
    const j = await ctx.POST("/cs/api/prompt_formula", { name: ctx.S.name, project: ctx.S.p, shot: s.id });
    if (!j.ok) { out.textContent = j.error || "Could not build the prompt."; return; }
    last = j; show();
  } }, iconEl("wand"), "Show prompt in order");
  const copy = h("button", { cls: "csx-ghost", onclick: async () => { try { await navigator.clipboard.writeText(out.textContent); ctx.toast && ctx.toast("Prompt copied", "pass"); } catch { /* clipboard blocked */ } } }, iconEl("clipboard-check"), "Copy");
  const el = h("div", { cls: "csx-look" },
    h("div", { cls: "csx-section-title" }, "Look"),
    h("div", { cls: "csx-drawer-grid" },
      ctx.field("Depth of field", pick(h, s, "aperture", D.apertures, { label: "Depth of field", blank: false, initial: "off", after })),
      ctx.field("Light", pick(h, s, "light_preset", D.lights, { label: "Light", blank: false, initial: "", after })),
      h("div", { style: { gridColumn: "1 / 2", marginTop: "-8px", marginBottom: "12px" } }, apHint),
      h("div", { style: { gridColumn: "2 / 3", marginTop: "-8px", marginBottom: "12px" } }),
      ctx.field("Something in the air", pick(h, s, "atmosphere", D.atmospheres, { label: "Atmosphere", blank: false, initial: "none", after })),
      h("label", { cls: "csx-row csx-look-back" }, back, "Light from behind (backlight)"),
      h("div", { style: { gridColumn: "1 / -1", marginTop: "-8px", marginBottom: "12px" } }, atmHint)),
    adds,
    h("div", { cls: "csx-row" }, helper, ctx.field("", target), copy),
    out);
  update();
  return { el, update };
}
