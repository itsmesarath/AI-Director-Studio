// The project menu moves a whole film directly to the Studio bin. Individual items retain their dependency previews.
// Only Empty the bin, with the typed word EMPTY, removes files for good. Nothing here deletes by itself.
import { h, btn, field } from "./ui.js";
import { MOVE_WORD, PROJECT_WORD, deleteWords, emptyWords, binRow, movedWord, restoredWord, typed } from "./bin_logic.js";

const q = (o) => new URLSearchParams(Object.fromEntries(Object.entries(o).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)])));
const lines = (list) => h("div", { style: { display: "grid", gap: "8px" } }, list.map((x) => h("p", { cls: "t-body" }, x)));

// The quiet button that opens a delete dialog: the word Delete in warn ink, never the accent.
// With no label it is an icon button, named by `title`.
export function deleteButton(label, onclick, title, ic) {
  const b = btn(label, { quiet: true, title, onclick, icon: ic || (label ? null : "trash"), label: label ? null : title });
  b.classList.add("is-danger");
  return b;
}

// One delete in a film: kind is item, version, scene, shot, take or still; args are its ids ({id, n} or {scene}).
// `after` runs once it is in the bin (before the project is read again), to let go of what the page had selected.
export async function openDelete(ctx, kind, args, after) {
  const { S, get, post, reload, toast, dialog } = ctx, name = S.name;
  let pre;
  try { pre = await get("/ads/api/bin/preview?" + q({ name, kind, ...args })); } catch (e) { return toast(e.message, "bad"); }
  if (S.name !== name || S.view !== "app") return null;
  const w = deleteWords(kind, pre, S.data.project, S.data.names || {});
  const why = h("span", { cls: "ads-why grow" });
  const go = deleteButton(w.button, async () => {
    go.disabled = true; why.textContent = "";
    let r;
    try { r = await post(`/ads/api/bin/${kind}`, { name, ...args, ...w.send, confirm: MOVE_WORD }); }
    catch (e) { go.disabled = false; why.textContent = e.message; return; }
    d.remove();
    if (after) after(r);
    await reload();
    const note = toast(movedWord(r), "info", ["Undo", () => restore(ctx, name, r.entry)]);
    if (note && note.setAttribute) note.setAttribute("data-entry", r.entry);  // goes when the entry is restored or emptied from the bin page
  });
  const d = dialog(w.title, lines(w.lines), [why, btn("Cancel", { quiet: true, onclick: () => d.remove() }), go]);
  return d;
}

// The Undo note of an entry that is no longer in the bin (restored, or emptied) can only fail: it goes.
export function dropUndo(root, entries, attr = "entry") {
  if (!root) return;
  const want = new Set(entries), a = attr === "entry" ? "data-entry" : "data-studio-entry";
  for (const t of root.querySelectorAll(`.ads-toast[${a}]`)) if (want.has(t.getAttribute(a))) t.remove();
}

async function restore(ctx, name, entry, then) {
  const { post, reload, toast } = ctx;
  try { const r = await post("/ads/api/bin/restore", { name, entry }); dropUndo(ctx.S && ctx.S.root, [entry]); await reload(); toast(restoredWord(r)); if (then) await then(); }
  catch (e) { toast(e.message, "bad"); }
}

// A typed-word dialog: the button is on only while the word is typed.
function typedDialog(ctx, w, extra, send) {
  const why = h("span", { cls: "ads-why grow" });
  const box = h("input", { maxlength: 16, "aria-label": `Type ${w.word} to confirm`, autocomplete: "off", spellcheck: "false" });
  const go = deleteButton(w.button, async () => {
    if (!typed(box.value, w.word)) { why.textContent = `Type ${w.word} first.`; return; }
    go.disabled = true; why.textContent = "";
    try { await send(w.word); d.remove(); } catch (e) { go.disabled = false; why.textContent = e.message; }
  });
  go.disabled = true;
  box.addEventListener("input", () => { go.disabled = !typed(box.value, w.word); });
  const d = ctx.dialog(w.title, h("div", { style: { display: "grid", gap: "12px" } }, lines(w.lines), extra || null, field(`Type ${w.word}`, box)),
    [why, btn("Cancel", { quiet: true, onclick: () => d.remove() }), go]);
  box.focus();
  return d;
}

// ---------------------------------------------------------------- a whole film (Projects page, a card's More menu)
const moving = new Set();
export async function deleteProject(ctx, p) {
  const { post, toast, S } = ctx;
  if (moving.has(p.name) || S.view !== "projects") return;
  moving.add(p.name);
  try {
    const r = await post("/ads/api/project/delete", { name: p.name, confirm: PROJECT_WORD });
    if (S.view === "projects") await ctx.go("projects");
    const note = toast(movedWord(r), "info", ["Undo", async () => {
      try {
        const b = await post("/ads/api/studio_bin/restore", { entry: r.entry });
        if (ctx.S.view === "projects") await ctx.go("projects");  // never pulls you out of a film you opened since
        toast(restoredWord(b));
      } catch (e) { toast(e.message, "bad"); }
    }]);
    if (note && note.setAttribute) note.setAttribute("data-studio-entry", r.entry);  // goes when a film is opened, or the entry leaves the Studio's bin
  } catch (e) { toast(e.message, "bad"); }
  finally { moving.delete(p.name); }
}

// ---------------------------------------------------------------- the bin pages
function page(ctx, title, sub, back, rows, foot) {
  const { pagehead } = ctx;
  return h("div", { cls: "ads-page is-in ads-binpage", "data-page": "bin" }, pagehead(title, sub, btn("Back", { onclick: back })),
    rows.length ? h("div", { cls: "ads-binlist", role: "list" }, rows) : h("p", { cls: "t-body dim", style: { padding: "48px 0" } }, "The bin is empty."), foot);
}

function row(e, actions) {
  const w = binRow(e);
  return h("div", { cls: "ads-binrow", role: "listitem" }, h("span", { cls: "tape t-meta" }, w.tape),
    h("div", { cls: "grow" }, h("p", { cls: "t-body ellipsis", title: w.label }, w.label), h("p", { cls: "t-meta" }, w.meta), w.why ? h("p", { cls: "t-meta" }, w.why) : null),
    actions(w));
}

// Menu > This film > Bin
export async function openBin(ctx) {
  const { S, get, post, toast, render } = ctx, name = S.name;
  let list;
  try { list = await get("/ads/api/bin?" + q({ name })); } catch (e) { return toast(e.message, "bad"); }
  if (S.name !== name || S.view !== "app") return;
  const again = () => openBin(ctx);
  const rows = list.entries.map((e) => row(e, (w) => w.action === "restore" ? btn("Restore", { main: true, onclick: () => restore(ctx, name, e.entry, again) })
    : w.action === "put_back" ? btn("Put back", { onclick: async () => {
      try { const r = await post("/ads/api/bin/put_back", { name, entry: e.entry }); await ctx.reload(); toast(r.note); await again(); } catch (x) { toast(x.message, "bad"); }
    } }) : null));
  const ew = emptyWords(list.entries);
  const foot = ew.can ? h("div", { style: { marginTop: "24px" } }, deleteButton("Empty the bin", () => typedDialog(ctx, ew, null, async (word) => {
    const r = await post("/ads/api/bin/empty", { name, entries: ew.entries, confirm: word });
    dropUndo(S.root, ew.entries);
    toast(`${r.emptied} ${r.emptied === 1 ? "entry was" : "entries were"} removed for good (${r.size}).`);
    await ctx.reload(); await again();
  }))) : null;
  S.page = page(ctx, "Bin", "What was deleted from this film. Restore puts it back as it was.", () => { S.page = null; render(); }, rows, foot);
  render();
}

// Projects page > Bin
export async function openStudioBin(ctx) {
  const { S, get, post, toast, render } = ctx;
  let list;
  try { list = await get("/ads/api/studio_bin"); } catch (e) { return toast(e.message, "bad"); }
  if (S.view !== "projects") return;
  S.studioBin = list.entries.length;  // the Projects page shows its Bin button while there is something in it
  const again = () => openStudioBin(ctx);
  const rows = list.entries.map((e) => row(e, (w) => w.action === "restore" ? btn("Restore", { main: true, onclick: async () => {
    try { const r = await post("/ads/api/studio_bin/restore", { entry: e.entry }); dropUndo(S.root, [e.entry], "studio"); toast(restoredWord(r)); S.projects = (await get("/ads/api/projects")).projects; await again(); }
    catch (x) { toast(x.message, "bad"); }
  } }) : null));
  const ew = emptyWords(list.entries);
  const foot = ew.can ? h("div", { style: { marginTop: "24px" } }, deleteButton("Empty the bin", () => typedDialog(ctx, ew, null, async (word) => {
    const r = await post("/ads/api/studio_bin/empty", { entries: ew.entries, confirm: word });
    dropUndo(S.root, ew.entries, "studio");
    toast(`${r.emptied} ${r.emptied === 1 ? "film was" : "films were"} removed for good (${r.size}).`);
    await again();
  }))) : null;
  S.page = page(ctx, "The Studio's bin", "Whole films that were deleted. Restore puts a film back under its own name.", () => { S.page = null; render(); }, rows, foot);
  render();
}
