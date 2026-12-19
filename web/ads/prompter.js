// AI Director Studio: the Prompter. A drawer that opens beside a Library picture's Make button (a shot's words are
// changed in Edit the shot since plan section 25, step 5b): the prompt as it stands, a style, the H3 mode,
// one line of what you want, and Refine. Refine asks the local AI for new wording and shows it beside the old; it never
// starts a run. Accept writes the prompt to the shot (or the Library item); the Make button then uses it.
import { h, icon, btn, field, keepPlace, saidOnce, markSaid } from "./ui.js";
import { wordDiff, targetKey, unkept, reusable, heldWord, answerWord, aiShown, staleAi, formOf, formWord, tickLine, tickStart, drawerLine, styleNote, keepOffered, boxUntouched, historyShown, HISTORY_SHOWN, undoSteps, historyWord, earlierLine, lookLine, refineLookLine, acceptStyle, prompterKinds } from "./prompter_logic.js";
import { passLine, usedLine, priceComing } from "./settings_logic.js";

// `held`: what is not kept yet, by target. The drawer shows one target at a time; closing it, or opening it on another
// shot, puts the wording you changed and an answer you have not accepted (or that is still being written) here, and
// the target's Prompter opens on it again. It lasts as long as the page is open.
const ui = { open: null, el: null, ctx: null, held: new Map() };
const HELD_MAX = 24;
const SOURCE_WORD = { studio: "Built in", folder: "Built in", yours: "Yours" };

function pick(options, value, onchange, label, disabled) {
  return h("span", { cls: "ads-select" }, h("select", { "aria-label": label, disabled, onchange: (e) => onchange(e.target.value) },
    options.map(([v, t]) => h("option", { value: v, selected: v === value }, t))), icon("down", 14));
}

// The button that sits beside a Library picture's Make button. target: { kind: "picture", id, recipe?, title, load: async () => ({ built }), refresh?: () => void }
// Library pictures only (prompterKinds, plan section 25, step 5b): a shot's clip and still are written in Edit the shot.
export function prompterButton(ctx, target, opts = {}) {
  if (!prompterKinds().includes(target.kind)) return null;
  return btn("Prompter", { icon: "pen", quiet: !!opts.quiet, disabled: !!opts.disabled, title: "Refine this prompt in a style with the local AI. Refining never starts a run.", onclick: () => openPrompter(ctx, target) });
}

// Close the drawer. What is not kept yet stays with its target (see `held`), and a note says so; `quiet` leaves the
// note out (the project is being left). Esc closes it too, wherever the focus is: the page's key handler does that.
export function closePrompter(quiet) {
  const st = ui.open, ctx = ui.ctx;
  if (ui.el) ui.el.remove();
  ui.el = null; ui.open = null;
  if (!st || !ctx) return;
  const key = targetKey(st.project, st.target);
  ui.held.delete(key);
  if (!unkept(st).any) return;
  ui.held.set(key, st);  // the newest last
  while (ui.held.size > HELD_MAX) ui.held.delete(ui.held.keys().next().value);
  st.away = true;
  const said = quiet === true ? "" : heldWord(st.target.title, st);
  if (said && ctx.S.root) ctx.toast(said);
}

// After the page redraws itself the open drawer stays as it is; only its place beside the inspector is set again.
export function keepPrompter(ctx) {
  if (!ui.open) return;
  ui.ctx = ctx;
  if (ui.el && ui.el.isConnected) seat(); else mount(false);
  draw();
}

// beside the Make button: the drawer sits against the inspector when there is room, and over the page when there is not
function seat() {
  const main = ui.ctx.S.root.querySelector(".ads-main");
  const insp = main.querySelector(".ads-inspector"), mr = main.getBoundingClientRect(), ir = insp ? insp.getBoundingClientRect() : null;
  ui.el.style.right = ir && ir.left - mr.left >= 420 ? Math.max(0, mr.right - ir.left) + "px" : "0px";
}

function mount(first) {
  const main = ui.ctx.S.root.querySelector(".ads-main");
  if (ui.el) ui.el.remove();
  ui.el = h("aside", { cls: "ads-prompter" + (first ? " is-in" : ""), role: "complementary", "aria-label": "Prompter" });  // it fades in once, when opened
  seat();
  main.append(ui.el);
}

import { styleLine } from "./words_logic.js";
const blank = (project, target) => ({ project, target, text: "", built: "", info: null, lib: null, own: "", variant: "", mode: "", want: "", result: null, busy: false, error: "",
  editing: false, edited: "", note: "", handbook: true, slots: null, away: false, at: 0, older: false });

export async function openPrompter(ctx, target) {
  if (!prompterKinds().includes(target.kind)) return;  // a shot's words are changed in Edit the shot
  const project = ctx.S.name, key = targetKey(project, target);
  closePrompter(!!ui.open && targetKey(ui.open.project, ui.open.target) === key);  // opened again on the same thing: nothing to say
  ui.ctx = ctx;
  const held = ui.held.get(key);
  let st = (ui.open = held || blank(project, target));
  st.target = target;  // the newest way to read this target's prompt and to redraw its run card
  mount(true); draw();
  try {
    const [lib, src] = await Promise.all([ctx.get("/ads/api/prompter/styles"), target.load()]);
    if (ui.open !== st) return;
    if (held && !reusable(held, src.built)) {  // the plan changed since: what was held was written against another prompt
      ui.held.delete(key);
      st = ui.open = blank(project, target);
    }
    st.lib = lib; st.built = src.built;
    st.info = await ctx.post("/ads/api/prompter/open", { name: project, kind: target.kind, id: target.id, recipe: target.recipe || "", built: src.built });
    if (st !== held) {
      const acc = st.info.accepted;
      st.text = (src.current && src.current.trim()) || (acc && !acc.stale ? acc.text : src.built);
      st.own = st.info.style.from === "own" ? st.info.style.style : "";
      st.variant = "";
      // the tick decides the form Refine in the style writes: it starts at the film's form for this clip
      if (target.kind === "clip") st.handbook = tickStart(st.info, st.text);  // the form of the wording in the box, when the clip has it
    }
  } catch (e) { st.error = e.message; }
  if (ui.open === st) draw();
  countPasses(st);
}

// What a press of each pass sends and costs, as the server counts it from the request the pass builds (a cloud Direct
// sends the whole director skill with it), and the look the passes write a shot's words for. Reads only; nothing is sent.
async function countPasses(st) {
  const { ctx } = ui, t = st.target;
  if (!st.info) return;
  st.passes = null;  // being counted: a paid press waits for its price (priceComing)
  if (ui.open === st) draw();
  try {
    const r = await ctx.post("/ads/api/prompter/passes", { name: st.project, kind: t.kind, id: t.id, recipe: t.recipe || "", prompt: st.text, style: inForce(st), variant: st.variant,
      mode: st.mode, want: st.want, handbook: st.handbook, slots: st.slots || undefined });
    st.passes = r;
  } catch (e) { st.passes = { failed: e.message || "the server did not answer" }; }  // said under the buttons; the press is open, as for an unknown price
  if (ui.open === st) draw();
}
const ownKey = (st) => `own-style|${st.project}|${st.target.id}`;

// The director's check: what a prompt names (lens, camera move, light, air, sound) and what it leaves to chance. Advice only.
function craftList(items, lead) {
  if (!items || !items.length) return null;
  const miss = items.filter((x) => !x.ok), n = items.length;
  return [h("p", { cls: "t-body" }, `${lead}${n - miss.length} of ${n} points are named${miss.length ? ". Left to chance:" : "."}`),
    miss.length ? h("ul", { cls: "ads-list", style: { marginTop: "8px" } }, miss.map((x) => h("li", {}, icon("alert", 16), h("span", {}, x.text)))) : null];
}

// The detail check of the refined wording (ads/detail.py): what it still leaves to the engine's guess. Advice only.
function detailList(items, before) {
  if (!Array.isArray(items)) return null;
  const was = Array.isArray(before) ? before.length : null;
  return h("div", { style: { marginTop: "12px" } },
    h("p", { cls: "t-body" }, items.length ? `Detail check of the new wording: ${items.length} detail${items.length === 1 ? " is" : "s are"} left to the engine's guess${was !== null ? ` (${was} before)` : ""}.`
      : "Detail check of the new wording: each person's facing, hands, depth and direction are said."),
    items.length ? h("ul", { cls: "ads-list", style: { marginTop: "8px" } }, items.map((x) => h("li", {}, icon("alert", 16), h("span", {}, x)))) : null);
}

// Ask the server again what is accepted, the history and the check, after something was written.
async function refreshInfo(st) {
  const { ctx } = ui, t = st.target;
  try { st.info = await ctx.post("/ads/api/prompter/open", { name: ctx.S.name, kind: t.kind, id: t.id, recipe: t.recipe || "", built: st.built }); } catch (e) { /* the panel keeps what it had */ }
  countPasses(st);
}

// After Save the shot (F16), or an Accept refused for an older build: an open drawer on a shot's clip or still reads the
// built prompt and what is in force again, so it never goes on saying an out-of-date prompt is in use. A box that held
// words the drawer had put there (the built prompt, the words in force, the accepted prompt) shows the words in force
// now, also while an answer is open; wording you changed stays. An answer written for the build before is marked: its
// Accept is off, and it says to write it again.
export async function refreshPrompter(ctx) {
  const st = ui.open;
  if (!st || !st.info || !st.target || st.target.kind === "picture" || !st.target.load) return;
  const untouched = boxUntouched(st.text, st.built, st.info.in_force, st.info.accepted), before = st.built;
  try {
    const src = await st.target.load();
    if (ui.open !== st) return;
    st.built = src.built;
    await refreshInfo(st);
    if (ui.open !== st) return;
    if (untouched) { st.text = st.info.in_force ? st.info.in_force.text : st.built; st.slots = null; }
    if (st.result && String(before || "").trim() !== String(st.built || "").trim()) st.result.old = st.result.old || OLD_ANSWER;
  } catch (e) { /* the drawer keeps what it had; the next open reads it again */ }
  draw();
}
const OLD_ANSWER = "This answer was written for the shot before it was changed, so it cannot be accepted. Refine or direct again to write it for the shot as it is now.";

const inForce = (st) => st.own || (st.info ? st.info.film_style.style : "");
const styleOf = (st, slug) => (st.lib ? st.lib.styles.find((s) => s.slug === slug) : null);

async function setStyle(st, slug) {
  const { ctx } = ui, t = st.target;
  try {
    const body = { name: ctx.S.name, kind: t.kind, id: t.id, style: slug, variant: "" };
    const r = await ctx.post("/ads/api/prompter/style", body);
    st.info.style = r.style;
    st.own = r.style.from === "own" ? r.style.style : "";
    st.variant = "";
    await ctx.reload();  // the page's copy of the film now has the choice too
  } catch (e) { ctx.toast(e.message, "bad"); }
  draw();
}

// One pass over the prompt in the box. step: "style" (Refine in the style: the handbook, the shared rules, the one style) or
// "direct" (Direct the shot: the director's craft). Each is one call to the local AI; neither starts a run.
async function refine(st, step) {
  const { ctx } = ui, t = st.target, slug = inForce(st);
  st.step = step || st.step || "style";
  st.busy = true; st.error = ""; st.result = null; st.editing = false; st.away = false; draw();
  try {
    // `ai`: the AI this drawer showed under its buttons (a cloud model with its price, or the local one). When another
    // is chosen in Settings by now, the server sends nothing and says which; the line is drawn again and you press again.
    // `handbook`: ticked, Refine in the style writes MiniMax H3's fields; not ticked, plain paragraphs. `slots`: the free parts
    // of plain wording in the box, as an earlier answer gave them, so the app can tell them from its own sentences.
    st.result = await ctx.post("/ads/api/prompter/refine", { name: st.project, kind: t.kind, id: t.id, prompt: st.text, style: slug, variant: st.variant, mode: st.mode, want: st.want, handbook: st.handbook, step: st.step,
      slots: st.slots || undefined, ai: aiShown(st.lib && st.lib.cloud) });
    st.edited = st.result.refined; st.at = Date.now();
    if (st.result.look && st.result.look.note && !saidOnce(ownKey(st))) { st.result.ownNote = st.result.look.note; markSaid(ownKey(st)); }
  } catch (e) {
    st.error = e.message;
    const now = staleAi(e);
    if (now && st.lib) { st.lib.cloud = now.cloud; if (ctx.S.data && ctx.S.name === st.project) ctx.S.data.cloud = now.cloud; countPasses(st); }
  }
  st.busy = false;
  if (ui.open === st) {
    draw();
    if (st.result) ui.el?.querySelector('[data-part="answer"]')?.scrollIntoView({ block: "start" });  // the comparison is under everything else: bring it into view
    return;
  }
  // The drawer was closed, or opened on something else, while this was being written. The answer (paid for, with a
  // cloud model) is held for its target, and a note that stays says so. A failure is said too: it names what was used.
  if (!ctx.S.root || ctx.S.name !== st.project) return;
  if (st.result) ctx.toast(`${t.title}: the answer is ready. It is held, not kept yet.`, "info", ["Show it", () => openPrompter(ctx, st.target)]);
  else if (st.error) ctx.toast(`${t.title}: the answer did not come. ${st.error}`, "bad");
}

// `warnings`: what the refine said about this wording (its answer's list). They are kept with the accepted prompt.
// `form` and `slots` (a clip): the form of the wording, and the free parts of plain wording as the answer gave them.
// `builtSha` (a refine's built_sha): the build the wording came from; without it the server uses the page's built prompt.
// `by` (a directed prompt): the AI that wrote it, named in the source line ("Directed by ...").
// `look` (a directed answer on a shot): the style of the film's look it was written for, kept with it in place of the drawer's style.
async function accept(st, text, source, mode, warnings, form, slots, builtSha, by, look) {
  const { ctx } = ui, t = st.target;
  try {
    const kept = acceptStyle(look, inForce(st), st.variant);
    const r = await ctx.post("/ads/api/prompter/accept", { name: ctx.S.name, kind: t.kind, id: t.id, recipe: t.recipe || "", text, built: st.built, style: kept.style, variant: kept.variant, want: st.want, mode: mode || "", source, ...(by ? { by } : {}),
      warnings: Array.isArray(warnings) ? warnings : [], ...(t.kind === "clip" ? { form: form || formOf(text), slots: slots || undefined, built_sha: builtSha || undefined } : {}) });
    st.info.accepted = r.accepted; st.info.history = r.history.slice().reverse();
    st.text = r.accepted.text; st.slots = r.accepted.slots || null; st.result = null; st.editing = false; st.away = false;
    ui.held.delete(targetKey(st.project, t));  // kept now: nothing is held for this target
    st.note = r.warnings.length ? r.warnings.map((w) => w[0].toUpperCase() + w.slice(1)).join(". ") + "." : "";
    ctx.toast(`${t.title}: this prompt is now used when it is made`);
    await refreshInfo(st);
    await ctx.reload();
    if (t.refresh) t.refresh();
  } catch (e) {
    // refused for an older build (409, old_build): said beside the press that was refused, and the drawer reads the shot again
    if (e.more && e.more.old_build) {
      if (st.result && source !== "edited") st.result.old = e.message; else st.note = e.message;
      await refreshPrompter(ctx);
      return;
    }
    st.error = e.message;
  }
  draw();
}

async function undo(st) {
  const { ctx } = ui, t = st.target;
  try {
    const r = await ctx.post("/ads/api/prompter/undo", { name: ctx.S.name, kind: t.kind, id: t.id, recipe: t.recipe || "" });
    st.info.accepted = r.accepted; st.info.history = r.history.slice().reverse();
    st.text = r.accepted ? r.accepted.text : st.built; st.slots = (r.accepted && r.accepted.slots) || null; st.result = null; st.note = ""; st.away = false;
    ui.held.delete(targetKey(st.project, t));
    ctx.toast(r.accepted ? "Stepped back to the prompt before" : "Back to the built prompt");
    await refreshInfo(st);
    await ctx.reload();
    if (t.refresh) t.refresh();
  } catch (e) { ctx.toast(e.message, "bad"); }
  draw();
}

function diffView(st) {
  const d = wordDiff(st.result.original, st.result.refined);
  const col = (title, list, cls) => h("div", { cls: "col" }, h("p", { cls: "t-meta" }, title),
    h("div", { cls: "text ads-scroll", tabindex: 0, role: "group", "aria-label": title }, list.map((x) => (/^\n+$/.test(x.t) ? h("br") : [x.same ? x.t : h("span", { cls }, x.t), " "]))));
  return h("div", { cls: "ads-diff" }, col("Before", d.left, "gone"),
    st.editing ? h("div", { cls: "col" }, h("p", { cls: "t-meta" }, "Refined, edited by you"),
      h("textarea", { cls: "ads-prompt-edit", rows: 12, spellcheck: "false", "aria-label": "The refined prompt", oninput: (e) => { st.edited = e.target.value; } }, st.edited))
      : col(d.tooLong ? "Refined" : `Refined: ${d.added} new word${d.added === 1 ? "" : "s"}, ${d.removed} gone`, d.right, "new"));
}

function draw() {
  const st = ui.open, el = ui.el;
  if (!st || !el) return;
  const { ctx } = ui, t = st.target;
  const head = h("div", { cls: "head" }, h("div", { style: { flex: 1, minWidth: 0 } }, h("p", { cls: "t-card" }, "Prompter"), h("p", { cls: "t-meta ellipsis" }, t.title)),
    btn("", { quiet: true, icon: "x", title: "Close the Prompter (Esc)", onclick: () => closePrompter() }));
  if (!st.info || !st.lib) {
    el.replaceChildren(head, h("div", { cls: "body ads-scroll" }, h("p", { cls: "t-body" + (st.error ? "" : " dim"), style: st.error ? { color: "var(--warn)" } : null }, st.error || "Opening the prompt...")));
    return;
  }
  const slug = inForce(st), style = styleOf(st, slug), film = styleOf(st, st.info.film_style.style);
  const ai = st.lib.ai || {}, acc = st.info.accepted;
  const cloud = st.lib.cloud || null;  // a cloud model chosen in Settings writes in place of the local AI
  const sec = (title, ...kids) => h("section", { cls: "ads-sec" }, title ? h("p", { cls: "t-meta" }, title) : null, kids);
  const area = h("textarea", { cls: "ads-prompt-edit", rows: 9, spellcheck: "false", "aria-label": "The prompt now", oninput: () => { st.text = area.value; st.slots = null; paint(); } }, st.text);
  const state = h("span", { cls: "t-meta", style: { flex: 1, minWidth: "160px" } });
  const keep = btn("Keep this wording", { quiet: true, title: "Write this wording to the shot as it is, without refining", onclick: () => accept(st, st.text, "edited", st.info.runs_as, [], formOf(st.text), st.slots) });
  // what the refine said about the accepted prompt, shown while that prompt is the one in the box
  const kept = h("div", {}, ((acc && acc.warnings) || []).map((w) => h("p", { cls: "t-meta", style: { color: "var(--warn)", marginTop: "8px" } }, w)));
  // a shot's clip or still: the line comes from the server's one answer to which words are in force (in_force), the
  // same line the run card and Edit the shot say. A Library picture keeps its own line.
  const f = st.info.in_force || null;
  const paint = () => {
    const now = st.text.trim(), isAcc = acc && !acc.stale && now === acc.text.trim(), isBuilt = now === st.built.trim();
    kept.hidden = !isAcc || !kept.childNodes.length;
    const accL = acc && { ...acc, label: (f && f.accepted && f.accepted.label) || "" };
    state.textContent = f ? drawerLine(f, st.text, accL, st.built)
      : isAcc ? `Accepted here${formWord(acc.form) ? ", " + formWord(acc.form) : ""}${acc.at ? ", on " + acc.at.replace("T", " at ").slice(0, 19) : ""}. The Make button uses it.` : isBuilt ? "Built by the app. The Make button uses it." : "Changed by you, not kept yet.";
    // not for an accepted prompt that is out of date: keeping it again would carry old words into the shot as it is now
    keep.style.display = (f ? keepOffered(f, st.text, acc, st.built) : !(isAcc || isBuilt)) ? "" : "none";
  };
  // the style chosen now is not the one the accepted prompt was written in (F8): said, and the prompt is not changed
  const styleSaid = styleNote(acc, slug, (s) => styleOf(st, s)?.name || "");
  paint();
  // settings.prompter.style: where the Prompter starts for a shot with no style of its own, not the film's look (Story)
  const styleOptions = [["", film ? `Where the Prompter starts: ${film.name}` : "No style chosen"], ...st.lib.styles.map((s) => [s.slug, s.name + (s.edited ? " (edited)" : "")])];
  const why = !slug ? "Choose a style first." : !ai.reachable ? (ai.why || "The local AI is not running.") : !ai.installed ? `The local AI has no model called ${ai.model}.` : "";
  // a paid press is made on a price: while the server counts what one press sends, the passes wait (review of step 3)
  const waiting = priceComing(cloud, st.passes);
  const go = btn("Refine in the style", { main: true, disabled: st.busy || !slug || waiting, title: waiting ? "Counting the price of one press" : slug ? "Put the shot into the style, with the handbook and the shared rules" : "Choose a style first", onclick: () => refine(st, "style") });
  const direct = btn("Direct the shot", { disabled: st.busy || waiting, title: waiting ? "Counting the price of one press" : "Keep the look; add the camera move, the lens, the light, the air and the sound, from your director skill", onclick: () => refine(st, "direct") });
  const r = st.result;
  const look = (st.passes && st.passes.look) || null;  // a shot's clip or still: the film's look, which Direct writes for
  const lookSaid = look ? [refineLookLine(style, style && st.variant ? style.variants.find((v) => v.key === st.variant) : null, look), lookLine(look, "Direct"),
    look.note && !saidOnce(ownKey(st)) ? look.note : ""].filter(Boolean).join(" ") : "";
  // drawn again on every press: the drawer keeps its scroll, the control you were in and what you had typed there
  keepPlace(el, [".body"], () => el.replaceChildren(head, h("div", { cls: "body ads-scroll" },
    sec("The prompt now", area, h("div", { style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap", marginTop: "4px" } }, state, keep),
      kept,
      // a shot's clip or still says it in the line above (in_force); a Library picture has no such line
      acc && acc.stale && !f ? h("p", { cls: "t-meta", style: { color: "var(--warn)", marginTop: "8px" } }, "The built prompt has changed since a prompt was accepted here (the plan, the Library's words or the Studio's own wording), so the built prompt is in use. Refine again to bring the style back.") : null,
      st.note ? h("p", { cls: "t-meta", style: { color: "var(--warn)", marginTop: "8px" } }, st.note) : null),
    (st.info.craft || []).length ? sec("Director's check", craftList(st.info.craft, "In the prompt in use, "),
      st.info.craft.some((x) => !x.ok) ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "Refine writes these in. They are advice: the clip can be made without them.") : null) : null,
    sec("Style", pick(styleOptions, st.own, (v) => setStyle(st, v), "Style for this " + t.kind),
      style ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, styleLine(style) || SOURCE_WORD[style.source]) : null,
      styleSaid ? h("p", { cls: "t-meta", "data-part": "style-note", style: { marginTop: "8px", color: "var(--warn)" } }, styleSaid) : null,
      h("div", { cls: "ads-prow", style: { marginTop: "8px" } },
        ctx.openLook ? btn("Set the film's look in Story", { quiet: true, title: "Open Story, Look and places: the look every prompt states", onclick: () => ctx.openLook() }) : null,
        btn("Styles", { quiet: true, icon: "list", title: "Add, duplicate or edit a style", onclick: () => stylesDialog(st) }))),
    st.info.modes.length ? sec("H3 mode", pick([["", `Auto: ${st.info.mode_word}`], ...st.info.modes.map(([k, w]) => [k, w])], st.mode, (v) => { st.mode = v; draw(); }, "H3 mode"),
      st.mode && st.mode !== st.info.runs_as ? h("p", { cls: "t-meta", style: { color: "var(--warn)", marginTop: "8px" } }, `The Studio makes this shot as ${st.info.runs_as.toUpperCase()}. A ${st.mode.toUpperCase()} prompt can be copied from here, but not kept for this shot.`) : null) : null,
    sec(null, field("What I want", h("input", { value: st.want, maxlength: 400, placeholder: "quieter, more rain on the roof tiles", "aria-label": "What I want", oninput: (e) => { st.want = e.target.value; } }),
      "One line, in your own words. The story, the cuts and the spoken lines stay as the shot has them.")),
    // the tick decides the form Refine in the style writes (MiniMax H3's fields, or plain paragraphs), with or without the handbook
    t.kind === "clip" ? sec("Director's handbook", h("label", { cls: "ads-tick" },
      h("input", { type: "checkbox", checked: st.handbook, "aria-label": "Use the MiniMax H3 Promptor's handbook", "aria-describedby": "ads-prompter-tick-line", onchange: (e) => { st.handbook = e.target.checked; draw(); } }),
      h("span", { cls: "t-body" }, "Use the MiniMax H3 Promptor's handbook",
        h("span", { cls: "t-meta", id: "ads-prompter-tick-line", style: { display: "block" } }, tickLine(st.info.form_kind, st.handbook, (st.lib.promptor || {}).ok ? "" : ((st.lib.promptor || {}).why || "No copy of the MiniMax H3 Promptor was found. The Prompter works from its own rules."))),
        (st.lib.promptor || {}).ok ? h("span", { cls: "t-meta", style: { display: "block" } },
          `Its rules for staging, joining shots and camera words (${st.lib.promptor.uses.join("; ")}) and its note for the mode. Read from your copy${st.lib.promptor.commit ? " (" + st.lib.promptor.commit + ")" : ""}; none of its code runs.`) : null))) : null,
    sec("Two passes", h("div", { cls: "ads-prow" }, go, direct),
      h("p", { cls: "ads-why", style: { marginTop: "8px" } }, st.busy ? (cloud ? `${cloud.name} is writing. This can take a minute.` : "The local AI is writing. This takes a few seconds.")
        : cloud ? `${slug || (st.passes && st.passes.why && st.passes.why.style) ? "" : "Choose a style to refine in it. "}Refine puts the shot into the style. Direct keeps the look and adds the camera, lens, light, air and sound. ${passLine(cloud, st.passes)} Neither starts a run.`
        : (!ai.reachable ? (ai.why || "The local AI is not running.") : !ai.installed ? `The local AI has no model called ${ai.model}.`
        : `${slug ? "" : "Choose a style to refine in it. "}Refine puts the shot into the style. Direct keeps the look and adds the camera, lens, light, air and sound. Do one, or one after the other. Local AI: ${ai.model}. Neither starts a run.`)),
      lookSaid ? h("p", { cls: "t-meta", "data-part": "direct-look", style: { marginTop: "8px" } }, lookSaid) : null,
      st.error ? h("p", { cls: "t-body", style: { color: "var(--warn)", marginTop: "12px" } }, st.error) : null),
    r ? answer(sec((r.step === "direct" ? "Before and directed" : "Before and refined in the style") + (r.form_word ? `, ${r.form_word}` : ""), diffView(st),
      r.look ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, [lookLine(r.look, "Direct"), r.ownNote || ""].filter(Boolean).join(" ")) : null,
      r.form_note ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, r.form_note) : null,
      r.start_note ? h("p", { cls: "t-meta", style: { color: "var(--warn)", marginTop: "8px" } }, r.start_note) : null,
      st.away && st.at ? h("p", { cls: "t-meta", style: { color: "var(--warn)", marginTop: "8px" } }, answerWord(st.at, Date.now())) : null,
      r.ai ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, usedLine(r.ai)) : null,
      (r.craft || []).length ? h("div", { style: { marginTop: "12px" } }, craftList(r.craft, `Director's check: before, ${(r.craft_before || []).filter((x) => x.ok).length} of ${(r.craft_before || []).length}; refined, `)) : null,
      (r.warnings || []).map((w) => h("p", { cls: "t-meta", style: { color: "var(--warn)", marginTop: "8px" } }, w)),
      detailList(r.detail, r.detail_before),
      r.old ? h("p", { cls: "t-body", "data-part": "answer-old", style: { color: "var(--warn)", marginTop: "12px" } }, r.old) : null,
      h("div", { cls: "ads-prow", style: { marginTop: "12px" } },
        btn("Accept", { main: true, icon: "check", disabled: !r.fits || !!r.old, title: r.old ? "Written for the shot before it was changed" : r.fits ? "Write this prompt to the " + t.kind : "This mode does not fit the shot", onclick: () => { const changed = st.editing && st.edited.trim() !== r.refined.trim();
          // what the refine said about the wording stays with it; where it started from (start_note) does not.
          // built_sha: the build the wording came from, so a shot changed since leaves it out of date
          accept(st, changed ? st.edited : r.refined, changed ? "edited" : (r.step === "direct" ? "directed" : "refined"), r.mode, r.warnings || [], r.form, changed ? null : r.slots, r.built_sha,
            r.ai ? r.ai.name || r.ai.model : (st.lib.ai && st.lib.ai.model ? `the local AI (${st.lib.ai.model})` : "the local AI"), r.look ? { style: r.style, variant: r.variant } : null); } }),
        btn(st.editing ? "Show the comparison" : "Edit", { onclick: () => { st.editing = !st.editing; draw(); } }),
        btn("Again", { disabled: st.busy || waiting, title: "Ask the local AI for another answer to the same pass", onclick: () => refine(st, r.step) }),
        btn(r.step === "direct" ? "Continue from this" : "Continue: direct this", { disabled: st.busy || (waiting && r.step !== "direct"), title: "Put this wording in the box above without keeping it yet, so the other pass can work on it",
          onclick: () => { const changed = st.editing && st.edited.trim() !== r.refined.trim(); st.text = changed ? st.edited : r.refined; st.slots = changed ? null : r.slots || null;
            st.result = null; st.editing = false; if (r.step === "direct") draw(); else refine(st, "direct"); } }),
        !r.fits ? btn("Copy", { quiet: true, onclick: async () => { try { await navigator.clipboard.writeText(st.editing ? st.edited : r.refined); ctx.toast("Copied"); } catch (e) { ctx.toast("The browser did not allow the copy", "bad"); } } }) : null))) : null,
    // the list is drawn while earlier prompts are kept, accepted or not (the page review of the section 25 fixes, 1)
    sec("Earlier prompts", acc || st.info.history.length ? [h("p", { cls: "t-body" }, earlierLine(st.info.history, t.kind, !!acc)),
      // every earlier prompt is kept (none is trimmed away): the newest 20 are listed, and Show older lists the rest
      ...(() => { const hs = historyShown(st.info.history, st.older); return [
        hs.shown.length ? h("ul", { cls: "ads-list", style: { marginTop: "8px" } }, hs.shown.map((x) => h("li", {}, icon("dot", 16),
          h("span", {}, `${(x.at || "").replace("T", " ").slice(0, 16)} · ${styleOf(st, x.style)?.name || (x.source === "edited" ? "your wording" : "no style")}${historyWord(x)}`)))) : null,
        hs.older ? h("div", { style: { marginTop: "8px" } }, btn(`Show older (${hs.older})`, { quiet: true, onclick: () => { st.older = true; draw(); } })) : null,
        hs.back ? h("div", { style: { marginTop: "8px" } }, btn(`Show the newest ${HISTORY_SHOWN}`, { quiet: true, onclick: () => { st.older = false; draw(); } })) : null]; })(),
      acc ? h("div", { style: { marginTop: "12px" } }, btn(undoSteps(st.info.history) ? "Undo: the prompt before this" : "Undo: back to the built prompt", { icon: "undo", onclick: () => undo(st) })) : null]
      : h("p", { cls: "t-body dim" }, "Nothing accepted yet. The built prompt is in use.")))));
}
const answer = (el) => { el.setAttribute("data-part", "answer"); return el; };

// ---- styles: add, duplicate, edit. Your changes are saved apart from the built-in files, which are never written to.
function stylesDialog(st) {
  const { ctx } = ui;
  const reloadLib = async () => { st.lib = await ctx.get("/ads/api/prompter/styles"); draw(); };
  const rows = h("div", { style: { display: "grid", gap: "8px" } });
  let dlg = null;
  const paint = () => rows.replaceChildren(...st.lib.styles.map((s) => h("div", { cls: "ads-stylerow" },
    h("div", { style: { flex: 1, minWidth: 0 } }, h("p", { cls: "t-body" }, s.name), h("p", { cls: "t-meta" }, s.edited ? "Built in, edited by you" : SOURCE_WORD[s.source] || s.source)),
    btn("Edit", { quiet: true, onclick: () => { dlg.remove(); styleEditor(st, s, { slug: s.slug }, reloadLib); } }),
    btn("Duplicate", { quiet: true, onclick: () => { dlg.remove(); styleEditor(st, { ...s, name: s.name + " copy" }, { based_on: s.slug }, reloadLib); } }),
    s.edited ? btn("Back to built-in", { quiet: true, title: "Your edit of this style is taken away; the built-in wording is used again", onclick: async () => {
      try { await ctx.post("/ads/api/prompter/style_reset", { slug: s.slug }); await reloadLib(); paint(); ctx.toast(`${s.name} is back to its built-in wording`); } catch (e) { ctx.toast(e.message, "bad"); }
    } }) : null)));
  paint();
  dlg = ctx.dialog("Styles", h("div", { cls: "ads-words ads-scroll" }, rows,
    (st.lib.problems || []).map((p) => h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, p)),
    h("p", { cls: "t-meta" }, `Built-in styles are read from ${st.lib.folder}. Your own styles and your edits are saved in the Studio's user folder.`)),
  [btn("Add a style", { icon: "plus", onclick: () => { dlg.remove(); styleEditor(st, { name: "", description: "", style_addon: "", still_image_preamble: "", scene_direction: "" }, {}, reloadLib); } }),
    h("span", { cls: "grow" }), btn("Close", { main: true, onclick: () => dlg.remove() })]);
}

function styleEditor(st, s, how, done) {
  const { ctx } = ui;
  const name = h("input", { value: s.name || "", maxlength: 60, "aria-label": "Name" });
  const about = h("input", { value: s.description || "", maxlength: 300, "aria-label": "In one line" });
  const video = h("textarea", { rows: 9, spellcheck: "false", "aria-label": "The look, for clips" }, s.style_addon || "");
  const still = h("textarea", { rows: 5, spellcheck: "false", "aria-label": "The look, for stills" }, s.still_image_preamble || "");
  const why = h("span", { cls: "ads-why grow" }, "Saved for you. The built-in files are not changed.");
  const dlg = ctx.dialog(how.slug ? `Edit ${s.name}` : how.based_on ? "Duplicate a style" : "Add a style", h("div", { cls: "ads-words ads-scroll" },
    field("Name", name), field("In one line", about, "Shown under the style list."),
    field("The look, for clips", video, "Medium, colour, lenses and light, how things move, the default sound. Say what is there; it brings no characters or places of its own."),
    field("The look, for stills", still, "The same look in a few sentences, for pictures and stills.")),
  [why, btn("Cancel", { quiet: true, onclick: () => dlg.remove() }), btn("Save the style", { main: true, onclick: async () => {
    try {
      const r = await ctx.post("/ads/api/prompter/style_save", { ...how, fields: { name: name.value, description: about.value, style_addon: video.value, still_image_preamble: still.value, scene_direction: s.scene_direction || "" } });
      dlg.remove(); await done(); ctx.toast(`${r.style.name} saved`);
    } catch (e) { why.textContent = e.message; why.style.color = "var(--warn)"; }
  } })]);
}

export const prompterState = ui;
