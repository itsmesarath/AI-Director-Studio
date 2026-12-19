// AI Director Studio: the three things that do several steps on one press.
//   Plan with AI       one paid request to the model chosen in Settings; the plan is shown, and saved only by Use this plan.
//                      The plan is kept in the project until it is used or thrown away.
//   Direct every shot  one paid request for each shot, one at a time; each answer waits as a draft in the shot's Edit the
//                      shot, and nothing is used until it is put in the boxes and saved (plan section 25, step 6).
//   Make all           the Library's missing pictures, one after another; each arrives as a draft.
// Each opens on a card that says what it would do (and what it costs) and does nothing until its button is pressed.
// Nothing here tries anything twice. Everything stays editable by hand afterwards.
import { h, icon, btn } from "./ui.js";
import { usedLine } from "./settings_logic.js";
import { rowExtras, anyNotes, NOTES_ABOVE } from "./words_logic.js";
import { costRows, directRows, directSummary, directWord, DIRECT_WAIT, makeAllSummary, lineWord, arrivedWord, STATE_WORD, isSheetRow, SHEETS_WHY } from "./auto_logic.js";

// replaceChildren takes nodes only: this takes what h() takes (arrays, and nothing where a part is left out)
const fill = (el, ...kids) => { el.replaceChildren(); el.append(...kids.flat(Infinity).filter((k) => k != null && k !== false)); };
const kv = (rows) => h("div", { cls: "ads-kv" }, rows.map(([a, b]) => [h("span", { cls: "t-meta" }, a), h("span", {}, b)]));

// ---------------------------------------------------------------- Plan with AI
// One paid request, started from its cost card: the press sends the card's token back, and the server refuses a
// request without it, for another script or model, or sent twice. The answer is written into the project's folder the
// moment it arrives, so the plan is not lost if this dialog is closed: the Story page offers it until it is used or
// thrown away. `on.show(plan, script, ai)` shows a plan; `on.held()` shows the one that is waiting.
export async function planWithAI(ctx, text, on) {
  const { S, post, toast, dialog } = ctx, project = S.name, visit = S.visit;
  let r;
  try { r = await post("/ads/api/story/ai_card", { name: project, text }); } catch (e) { toast(e.message, "bad"); return; }
  if(S.name!==project||S.visit!==visit)return;
  const card = r.card, name = card.provider === "local" ? card.model : (S.data.cloud || {}).name || card.model;
  const why = h("span", { cls: "ads-why grow" }, r.blocked ? "" : "One press is one request.");
  // still the same look at this project. After the project was left, the page learns of the plan by reading the project.
  const here = () => !!S.root && S.name === project && S.visit === visit;
  const go = btn(`Plan with ${name}`, { main: true, disabled: !r.token, onclick: async () => {
    go.disabled = true; why.style.color = "";
    why.textContent = `${name} is planning the film. This can take a few minutes. The plan is kept in the project when it arrives, so it is not lost if this is closed.`;
    ctx.planning(true);
    let out = null, err = null;
    try { out = await post("/ads/api/story/propose_ai", { name: project, text, card: r.token }); } catch (e) { err = e; }
    const open = d.isConnected && here();
    if (out && open) { d.remove(); on.show(out.plan, text, { token: out.token, used: out.ai, words: out.words }); }
    // this dialog was closed while the plan was being written: the plan, or why there is none, is said in a note that stays
    else if (out && here()) toast(arrivedWord({ token: out.token, words: out.words }), "info", ["Look at the plan", () => on.held()]);
    else if (err && open) { why.textContent = err.message; why.style.color = "var(--warn)"; }  // the card is used up or refused: a new press starts from a new cost card
    else if (err && here()) toast(`Plan with AI: ${err.message}`, "bad");
    if (here()) ctx.planning(false);
  } });
  const d = dialog("Plan this film with AI", h("div", { style: { display: "grid", gap: "16px" } },
    h("p", { cls: "t-body dim" }, card.provider === "local" ? "Your local director will draft the scenes, shots and Library on this computer. Review the draft before applying it." : "The script goes to the model with your director skill and the craft digest. It plans the scenes and shots, describes every place, person and thing for the Library, and proposes pictures of a person in a place where several shots share one. You see the plan first; nothing is saved until you press Use this plan."),
    kv(costRows(card, name)),
    r.blocked ? h("p", { cls: "t-body", style: { color: "var(--warn)" } }, r.blocked) : null),
  [why, btn(r.blocked ? "Close" : "Cancel", { quiet: true, onclick: () => d.remove() }),
    r.held ? btn("Look at the plan", { title: "Show the plan that is waiting. Nothing is paid for again.", onclick: () => { d.remove(); on.held(); } }) : null, go]);
}

// ---------------------------------------------------------------- Direct every shot
export async function directAll(ctx, redo = false) {
  const { S, get, post, toast, dialog, reload } = ctx;
  const { name } = S, { rev, created } = S.data.project;
  const body = h("div", { style: { display: "grid", gap: "16px" } }, h("p", { cls: "t-body dim" }, "Counting the shots."));
  const why = h("span", { cls: "ads-why grow" });
  const main = btn("Direct", { main: true, disabled: true });
  const d = dialog("Direct every shot", body, [why, btn("Close", { quiet: true, onclick: () => d.remove() }), main]);
  d.setAttribute("data-keep", "");
  const fail = (e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };

  let shown = false;
  const progress = (job) => {
    shown = true;
    fill(body, h("p", { cls: "t-body", role: "status" }, directWord(job)),
      job.skipped.length ? h("ul", { cls: "ads-list" }, job.skipped.map((s) => h("li", {}, icon("alert", 16), h("span", {}, `${s.shot}${s.kind ? `, the ${s.kind}` : ""}: ${s.why}`)))) : null);
    main.style.display = job.status === "running" ? "" : "none";
    main.disabled = !!job.stopping;
    main.replaceChildren(h("span", { cls: "ellipsis" }, "Stop after this one"));
    main.onclick = async () => { try { ctx.job("directing", (await post("/ads/api/direct/stop", { name: S.name })).job); } catch (e) { fail(e); } };
    why.style.color = ""; why.textContent = job.status === "running" ? "Closing this does not stop it. The Story tab's button and the header show where it stands." : "";
  };
  // The job runs on the server whether this dialog is open or not. The page reads where it stands (one read for the
  // header, the Story button and this dialog) and reads the project again when it ends; this dialog only listens.
  const off = ctx.onJob("directing", (job) => { if (!d.isConnected) return off(); if (job && shown) progress(job); });

  let r;
  try { r = await post("/ads/api/direct/card", { name, redo }); } catch (e) { fill(body, h("p", { cls: "t-body", style: { color: "var(--warn)" } }, e.message)); return; }
  if (r.job && r.job.status === "running") { progress(r.job); ctx.job("directing", r.job); return; }
  const card = r.card;
  const styles = card.styles || [], current = card.look?.words || "";
  const picker = h("select", { "aria-label": "Visual style for all shots" },
    h("option", { value: "" }, card.look?.name ? "Keep current · " + card.look.name : current ? "Keep the film’s current look" : "No style selected"),
    styles.map(s => h("option", { value: s.slug }, s.name)),
    h("option", { value: ":custom" }, "Write a custom style…"));
  const custom = h("textarea", { rows: 4, maxlength: 900, "aria-label": "Custom visual style", placeholder: "Describe the medium, textures, colors and motion…", hidden: true }, current);
  const preview = h("p", { cls: "t-meta", style: { maxHeight: "7em", overflow: "auto" } }, current);
  const include = h("input", { type: "checkbox", checked: redo });
  include.checked = redo;
  const estimate = h("div", { style: { display: "grid", gap: "12px" } },
    h("p", { cls: "t-body" }, directSummary(card)),
    Number(card.shots ?? card.prompts ?? 0) ? h("p", { cls: "t-body", "data-part": "direct-wait" }, DIRECT_WAIT) : null,
    card.prompts ? kv(directRows(card, card.model)) : null,
    r.job ? h("p", { cls: "t-meta" }, "Last time: " + directWord(r.job)) : null);
  fill(body,
    h("div", { style: { display: "grid", gap: "8px" } },
      h("strong", {}, "Visual style for all shots"),
      h("span", { cls: "ads-select" }, picker, icon("down", 14)), custom, preview,
      h("p", { cls: "t-meta" }, "The film style guides every shot description, still and clip prompt. Weather and time of day follow each scene.")),
    h("label", { cls: "t-body" }, include, " Include shots already directed or edited by hand"),
    estimate);
  const shots = Number(card.shots ?? card.prompts ?? 0);
  const changed = () => !!picker.value || include.checked !== redo;
  const update = () => {
    const own = picker.value === ":custom";
    custom.hidden = !own;
    preview.hidden = own;
    preview.textContent = styles.find(s => s.slug === picker.value)?.words || current;
    estimate.hidden = changed();
    why.textContent = changed() ? "Review the updated estimate before directing. No AI requests yet." : shots ? "One request per shot. You can stop after any shot." : "";
    const action = picker.value ? "Apply style & update estimate" : "Update estimate";
    main.replaceChildren(h("span", { cls: "ellipsis" }, changed() ? action : shots ? `Direct ${shots} shot${shots === 1 ? "" : "s"}` : "Nothing to direct"));
    main.disabled = changed() ? own && !custom.value.trim() : !card.prompts || !r.token;
  };
  picker.onchange = () => { include.checked = !!picker.value || redo; update(); };
  include.onchange = custom.oninput = update;
  update();
  // The press sends back the token of the cost card it was made on. The server starts the line only for that card, once,
  // and gives the line the card's "at most" as its spending limit.
  main.onclick = async () => {
    main.disabled = true; why.textContent = ""; why.style.color = "";
    picker.disabled = include.disabled = custom.disabled = true;
    try {
      if (changed()) {
        if (picker.value) {
          const choice = picker.value === ":custom" ? { look_style: "", style: custom.value.trim() } : { look_style: picker.value };
          await post("/ads/api/project/words", { name, rev, created, direct_style: true, ...choice });
          await reload();
        }
        d.remove();
        if (S.name === name) return directAll(ctx, include.checked);
        return;
      }
      const job = (await post("/ads/api/direct/start", { name, ...(redo ? { redo } : {}), card: r.token })).job;
      progress(job); ctx.job("directing", job);
    }
    catch (e) {
      if (changed()) {
        picker.disabled = include.disabled = custom.disabled = main.disabled = false;
        fail(e);
        return;
      }
      fail(e); main.disabled = !e.offline;  // refused: a new press starts from a new cost card. No answer at all: the same card still stands
      // the card no longer stands (the film changed since it was counted): one press counts again, here (the page review of
      // the section 25 fixes, 3). Counting reads only; the new card's own press is the one that sends
      if (e.status === 409) {
        main.disabled = false;
        main.replaceChildren(h("span", { cls: "ellipsis" }, "Open the cost card again"));
        main.onclick = () => { d.remove(); directAll(ctx, redo); };
      }
    }
  };
}

// ---------------------------------------------------------------- Make all
export async function makeAll(ctx, priorities = null) {
  const name = ctx.S.name;
  const { S, get, post, dialog, reload } = ctx;
  const body = h("div", { style: { display: "grid", gap: "16px" } }, h("p", { cls: "t-body dim" }, "Looking at the Library."));
  const why = h("span", { cls: "ads-why grow" });
  const main = btn("Make", { main: true, disabled: true });
  const d = dialog("Library batch", body, [why, btn("Close", { quiet: true, onclick: () => d.remove() }), main]);
  d.querySelector(".ads-dialog").classList.add("is-wide");
  d.setAttribute("data-keep", "");
  const fail = (e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };
  const rows = (items, word) => h("ul", { cls: "ads-list" }, items.map((i) => h("li", {}, icon(i.state === "made" ? "check" : i.state === "failed" ? "alert" : i.ready === false ? "alert" : "image", 16),
    h("span", {}, h("span", { style: { color: "var(--ink)" } }, i.name), " · ", word(i)))));

  let shown = false;
  const progress = (line) => {
    shown = true;
    fill(body, h("p", { cls: "t-body", role: "status" }, lineWord(line)), rows(line.items, (i) => `${i.label}: ${STATE_WORD[i.state] || i.state}`));
    main.style.display = line.status === "running" ? "" : "none";
    main.disabled = !!line.stopping;
    main.replaceChildren(h("span", { cls: "ellipsis" }, "Stop after this one"));
    main.onclick = async () => { try { ctx.job("making", (await post("/ads/api/library/make_all_stop", { name: S.name })).line); } catch (e) { fail(e); } };
    why.style.color = ""; why.textContent = line.status === "running" ? "Closing this does not stop the line. The Library's button and the header show where it stands." : "";
  };
  // The line works on the server whether this dialog is open or not. The page reads where it stands and tells this
  // dialog; the list of what could be made (a dry run for every item) is asked for once, when the dialog opens.
  const off = ctx.onJob("making", (line) => { if (!d.isConnected) return off(); if (line && shown) progress(line); });

  let r;
  try { r = await get("/ads/api/library/make_all?name=" + encodeURIComponent(S.name)); } catch (e) { fill(body, h("p", { cls: "t-body", style: { color: "var(--warn)" } }, e.message)); return; }
  if (!d.isConnected || S.name !== name) return;
  if (r.line && r.line.status === "running") { progress(r.line); ctx.job("making", r.line); return; }
  const sum = makeAllSummary(r.list);
  const boxes = new Map(), summary = h("p", { cls: "t-body", role: "status" });
  const selected = () => sum.ready.filter(i => boxes.get(i.id).checked);
  function refresh() {
    const list = selected();
    summary.textContent = list.length ? makeAllSummary(list).text : sum.ready.length ? "Select at least one picture." : sum.text;
    main.disabled = !list.length;
    main.replaceChildren(h("span", { cls: "ellipsis" }, list.length ? "Make " + list.length + (list.length === 1 ? " picture" : " pictures") : "Nothing selected"));
    why.textContent = list.length ? "Only checked pictures will run, in the order shown." : "";
  }
  function choose(test) {
    for (const i of sum.ready) boxes.get(i.id).checked = test(i);
    for (const i of selected()) if (i.requires && boxes.has(i.requires)) boxes.get(i.requires).checked = true;
    refresh();
  }
  // what the press confirms is on the list before it: whose picture was added because the words name them, and how many
  // things there are to look at in each picture's words (a press opens them)
  const readyRows = h("ul", { cls: "ads-list" }, sum.ready.map((i) => {
    const x = rowExtras(i), texts = h("ul", { cls: "ads-list", hidden: true, style: { marginTop: "4px" } }, (i.note_texts || []).map((t) => h("li", {}, icon("alert", 16), h("span", { cls: "t-meta" }, t))));
    const open = x.look ? btn(x.look, { quiet: true, title: `What to look at in the words of ${i.name}`,
      onclick: () => { texts.hidden = !texts.hidden; open.setAttribute("aria-expanded", String(!texts.hidden)); } }) : null;
    open?.setAttribute("aria-expanded", "false");
    const box = h("input", { type: "checkbox", "aria-label": i.name, onchange: () => {
      if (box.checked && i.requires && boxes.has(i.requires)) boxes.get(i.requires).checked = true;
      if (!box.checked) for (const child of sum.ready) if (child.requires === i.id) boxes.get(child.id).checked = false;
      refresh();
    } });
    boxes.set(i.id, box);
    return h("li", {}, box, h("div", { style: { minWidth: 0, flex: 1 } },
      // a sheet's name already says what it is ("Meera's three-view sheet"): its row gives the engine and the time
      h("span", {}, h("span", { style: { color: "var(--ink)" } }, i.name), " · ", [isSheetRow(i) ? "" : i.label, i.engine, i.minutes != null ? `about ${Math.max(1, Math.round(i.minutes))} min` : ""].filter(Boolean).join(", "), x.added ? `, ${x.added}` : ""),
      open ? h("div", { style: { marginTop: "4px" } }, open) : null, open ? texts : null));
  }));
  const priority = i => priorities?.includes(i.id);
  fill(body, summary, anyNotes(sum.ready) ? h("p", { cls: "t-meta" }, NOTES_ABOVE) : null,
    sum.ready.length ? [h("div", { cls: "dir-row" },
      btn("Select all", { onclick: () => choose(() => true) }),
      btn("Clear", { onclick: () => choose(() => false) }),
      priorities?.length ? btn("Priorities", { onclick: () => choose(priority) }) : null),
      sum.ready.some(i => i.requires) ? h("p", { cls: "t-meta" }, "Selecting a sheet also selects the design it needs. Clearing a design clears its dependent sheet.") : null, readyRows] : null,
    r.list.some(isSheetRow) ? h("p", { cls: "t-meta" }, SHEETS_WHY) : null,
    r.note ? h("p", { cls: "t-meta" }, r.note) : null, // the six-panel character sheet is not on this line: it has its own press
    sum.waiting.length ? [h("p", { cls: "t-meta" }, "Waiting"), rows(sum.waiting, (i) => i.why || "Cannot be made yet.")] : null,
    r.line ? h("p", { cls: "t-meta" }, "Last time: " + lineWord(r.line)) : null);
  choose(priorities?.length ? priority : () => true);
  main.onclick = async () => {
    const ids = selected().map(i => i.id);
    if (!ids.length || S.name !== name) return;
    main.disabled = true; why.textContent = ""; why.style.color = "";
    body.inert = true;
    try {
      const line = (await post("/ads/api/library/make_all", { name, confirm: r.confirm, ids, rev: r.rev })).line;
      if (S.name !== name) return;
      progress(line); ctx.job("making", line); reload();
    } catch (e) { fail(e); main.disabled = false; }
    finally { body.inert = false; }
  };
}
