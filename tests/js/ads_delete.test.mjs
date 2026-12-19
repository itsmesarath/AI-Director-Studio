// AI Director Studio: deleting and the bin, on the page. The words each delete dialog says, the flags its press sends,
// the typed words, and that opening a dialog or a bin page only reads: a delete goes out only on its own button.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { install, texts, button, settle } from "./ads_dom.mjs";
import { MOVE_WORD, PROJECT_WORD, EMPTY_WORD, sizeWord, dateWord, typed, shotHolds, deleteWords, emptyWords, binRow, movedWord, restoredWord } from "../../web/ads/bin_logic.js";

const project = {
  library: { CH_MIRA: { name: "Mira", versions: [{ n: 1 }, { n: 2 }] }, CH_MIRA_FESTIVAL: { name: "Mira", versions: [{ n: 1 }] } },
  shots: { S03: { still: { versions: [{ n: 1 }] }, takes: [{ n: 1 }, { n: 2 }] }, S04: { still: { versions: [] }, takes: [], layout: { versions: [{ n: 1 }] } } },
};
const names = { CH_MIRA: "Mira", CH_MIRA_FESTIVAL: "Mira (festival)" };

test("sizes, dates and the typed words", () => {
  assert.equal(sizeWord(0), "0 KB");
  assert.equal(sizeWord(1500), "1 KB");
  assert.equal(sizeWord(5 * 1024 ** 2), "5.0 MB");
  assert.equal(sizeWord(3 * 1024 ** 3), "3.0 GB");
  assert.equal(dateWord("2026-11-20T10:15:03"), "2026-11-20 10:15");
  assert.equal(MOVE_WORD, "BIN"); assert.equal(PROJECT_WORD, "DELETE"); assert.equal(EMPTY_WORD, "EMPTY");
  assert.ok(typed(" DELETE ", "DELETE"));
  for (const no of ["delete", "DELET", "", null, "DELETE IT"]) assert.ok(!typed(no, "DELETE"));
  assert.equal(shotHolds(project.shots.S03), "1 still, 2 clips");
  assert.equal(shotHolds(project.shots.S04), "0 stills, 1 layout, 0 clips");
});

test("an item's dialog lists its folder, the shots it leaves and that it can be restored", () => {
  const pre = { label: "Mira and 1 more", files: 3, size: "2.0 MB", affected: { items: ["CH_MIRA", "CH_MIRA_FESTIVAL"], shots: ["S03", "S05"] }, notes: [], flags: {} };
  const w = deleteWords("item", pre, project, names);
  assert.equal(w.title, "Delete Mira and 1 more?");
  assert.deepEqual(w.lines, ["Mira: 2 pictures", "Mira (festival): 1 picture", "Taken out of these shots: S03, S05 (their stills and clips will need redoing).",
    "3 files, 2.0 MB. You can restore it from the bin."]);
  assert.equal(w.button, "Move to the bin");
  assert.deepEqual(w.send, {});
});

test("the approved picture, the kept take and the approved still say what goes with them, and send their own flag", () => {
  const v = deleteWords("version", { label: "Mira, picture 2", files: 1, size: "1.0 MB", flags: { approved: true }, affected: {} }, project, names);
  assert.equal(v.lines[0], "Mira will have no approved picture. Shots that use it will be blocked until another is approved.");
  assert.deepEqual(v.send, { accept_none: true });
  assert.deepEqual(deleteWords("version", { label: "Mira, picture 1", files: 1, size: "1.0 MB", flags: { approved: false }, affected: {} }, project, names).send, {});
  const t = deleteWords("take", { label: "S04 take 3", files: 2, size: "9.0 MB", flags: { kept: true }, affected: { shots: ["S04"] }, notes: ["S05 carries on from S04's clip: it will need redoing"] }, project, names);
  assert.deepEqual(t.lines.slice(0, 2), ["Take 3 is the kept take. The Cut will have no clip for S04.", "S05 carries on from S04's clip: it will need redoing."]);
  assert.deepEqual(t.send, { unkeep: true });
  const s = deleteWords("still", { label: "S04 still 1", files: 1, size: "1.0 MB", flags: { approved: true }, affected: { shots: ["S04"] } }, project, names);
  assert.equal(s.lines[0], "Still 1 is the approved still. S04 will have no approved still until another is approved.");
  assert.deepEqual(s.send, { unapprove: true });
});

test("a scene lists its shots with what each holds, and the shot after it", () => {
  const w = deleteWords("scene", { label: "Scene 2 and its 2 shots", files: 3, size: "4.0 MB", affected: { shots: ["S03", "S04"] }, notes: ["S05 opens on S04's last frame: it will need redoing"] }, project, names);
  assert.deepEqual(w.lines, ["S03: 1 still, 2 clips", "S04: 0 stills, 1 layout, 0 clips", "S05 opens on S04's last frame: it will need redoing.", "3 files, 4.0 MB. You can restore it from the bin."]);
});

test("one project action moves to the Studio bin, suppresses repeats and offers Undo", async () => {
  const {deleteProject}=await import("../../web/ads/bin.js");
  const calls=[],notes=[],pages=[];
  const ctx={S:{view:"projects"},go:async page=>pages.push(page),
    post:async(path,body)=>{calls.push([path,body]);return {entry:"test-move",label:"Test film",kind:"project"};},
    toast:(text,kind,action)=>{notes.push({text,kind,action});}};
  const film={name:"temporary sample"};
  await Promise.all([deleteProject(ctx,film),deleteProject(ctx,film)]);
  assert.deepEqual(calls,[["/ads/api/project/delete",{name:film.name,confirm:PROJECT_WORD}]]);
  assert.equal(notes[0].action[0],"Undo");
  await notes[0].action[1]();
  assert.deepEqual(calls[1],["/ads/api/studio_bin/restore",{entry:"test-move"}]);
  assert.deepEqual(pages,["projects","projects"]);
});

test("permanent emptying still requires the typed word", () => {
  const e = emptyWords([{ entry: "a", label: "Mira", at: "2026-11-20T10:00:00", bytes: 2048, state: "in_bin" }, { entry: "b", label: "S04 take 1", at: null, bytes: 0, state: "partial" }]);
  assert.deepEqual(e.entries, ["a"]);  // a delete that stopped part way is never emptied
  assert.deepEqual(e.lines, ["Mira · 2026-11-20 10:00 · 2 KB", "1 entry, 2 KB in all.", "These files are removed for good. Type EMPTY to confirm."]);
  assert.ok(e.can && !emptyWords([]).can);
});

test("a row of the bin: restore, put back, or why not", () => {
  assert.deepEqual(binRow({ kind: "item", label: "Mira", at: "2026-11-20T10:00:00", bytes: 1024, state: "in_bin", restorable: true }),
    { tape: "Library", label: "Mira", meta: "2026-11-20 10:00 · 1 KB", action: "restore", why: "" });
  assert.equal(binRow({ kind: "shot", state: "in_bin", restorable: false, why_not: "S07's scene 3 is not in the film." }).why, "S07's scene 3 is not in the film.");
  assert.equal(binRow({ kind: "take", state: "partial", restorable: false }).action, "put_back");
  assert.equal(movedWord({ label: "S04 take 3", note: "" }), "S04 take 3 moved to the bin");
  assert.equal(restoredWord({ restored: "Mira", note: "Version 2 comes back as a draft" }), "Mira is back. Version 2 comes back as a draft.");
});

test("opening a delete dialog only reads; the delete goes out on its own button, with BIN and the flag", async () => {
  const dom = install(async (c) => {
    if (c.path === "/ads/api/bin/preview") return { ok: true, label: "S04 take 3", files: 2, bytes: 10, size: "1 KB", flags: { kept: true }, affected: { shots: ["S04"] }, notes: [] };
    if (c.path === "/ads/api/bin/take") return { ok: true, entry: "20261120_101010_take_S04_3_ab12", label: "S04 take 3", note: "" };
    if (c.path === "/ads/api/bin/restore") return { ok: true, restored: "S04 take 3", note: "" };
    return { ok: true };
  });
  const { openDelete } = await import("../../web/ads/bin.js");
  const body = document.body, toasts = [];
  let reloads = 0, after = 0;
  const ctx = {
    S: { name: "lamp", view: "app", data: { project, names } },
    get: async (path) => (await (await fetch(path)).json()),
    post: async (path, b) => (await (await fetch(path, { method: "POST", body: JSON.stringify(b) })).json()),
    reload: async () => { reloads++; },
    toast: (text, kind, action) => toasts.push({ text, action }),
    dialog: (title, inner, actions) => { const bg = document.createElement("div"); bg.className = "ads-dialog-bg"; bg.setAttribute("aria-label", title); bg.append(inner, ...actions.flat()); body.append(bg); return bg; },
  };
  await openDelete(ctx, "take", { id: "S04", n: 3 }, () => after++);
  await settle();
  assert.deepEqual(dom.calls.map((c) => c.method), ["GET"]);  // opening it only read
  const bg = body.querySelector(".ads-dialog-bg");
  assert.equal(bg.getAttribute("aria-label"), "Delete S04 take 3?");
  assert.match(texts(bg), /Take 3 is the kept take/);
  const go = button(bg, "Move to the bin");
  assert.ok(go && go.classList.contains("is-danger") && !go.classList.contains("is-main"));  // warn ink, never the accent
  button(bg, "Cancel").click();
  await settle();
  assert.equal(dom.calls.length, 1);  // Cancel sends nothing
  await openDelete(ctx, "take", { id: "S04", n: 3 }, () => after++);
  await settle();
  button(body.querySelector(".ads-dialog-bg"), "Move to the bin").click();
  await settle();
  const sent = dom.calls.filter((c) => c.method === "POST");
  assert.deepEqual(sent.map((c) => [c.path, c.body]), [["/ads/api/bin/take", { name: "lamp", id: "S04", n: 3, unkeep: true, confirm: "BIN" }]]);
  assert.equal(after, 1); assert.equal(reloads, 1);
  assert.equal(toasts[0].text, "S04 take 3 moved to the bin");
  assert.equal(toasts[0].action[0], "Undo");
  toasts[0].action[1]();  // Undo puts it back
  await settle();
  assert.deepEqual(dom.calls.at(-1).path, "/ads/api/bin/restore");
  assert.deepEqual(dom.calls.at(-1).body, { name: "lamp", entry: "20261120_101010_take_S04_3_ab12" });
});

test("the interface check never presses a delete, and names a delete it sees sent", () => {
  const src = readFileSync(new URL("../../web/ads/selfcheck.js", import.meta.url), "utf8");
  assert.match(src, /!x\.classList\.contains\("is-danger"\)/);
  assert.match(src, /const DELETES = /);
  // every delete route is a POST: the tour lets only GETs (and the reads it names) through
  const routes = readFileSync(new URL("../../ads/web_routes.py", import.meta.url), "utf8");
  for (const r of ["bin/item", "bin/version", "bin/scene", "bin/shot", "bin/take", "bin/still", "bin/restore", "bin/put_back", "bin/empty", "project/delete", "studio_bin/restore", "studio_bin/empty"]) {
    assert.match(routes, new RegExp(`post\\("${r.replace("/", "\\/")}"`), r);
  }
  for (const r of ["bin", "bin/preview", "studio_bin", "project/delete_preview"]) assert.match(routes, new RegExp(`get\\("${r.replace("/", "\\/")}"`), r);
});

// ---------------------------------------------------------------- the review of 646cb8b
test("the dialogs say what else goes or waits, one shot in the singular, and a take's length", () => {
  const one = deleteWords("item", { label: "Cave", files: 1, size: "1 KB", affected: { items: ["CH_MIRA"], shots: ["S01"] }, notes: [],
    also: ["The words for CAVE in Look and places go too. They come back with Restore."] }, project, names);
  assert.deepEqual(one.lines.slice(1), ["Taken out of S01 (its still and clip will need redoing).", "The words for CAVE in Look and places go too. They come back with Restore.",
    "1 file, 1 KB. You can restore it from the bin."]);
  const film = { fps: 24, shots: { S04: { takes: [{ n: 3, frames: 120, width: 720, height: 1280 }] } } };
  const t = deleteWords("take", { label: "S04 take 3", files: 1, size: "9.0 MB", flags: {}, affected: { shots: ["S04"] } }, film, {});
  assert.equal(t.lines[0], "Take 3, 5.0 s, 720 x 1280.");
  const s = deleteWords("still", { label: "S04 still 1", files: 1, size: "1 KB", flags: { approved: true }, affected: { shots: ["S04"] },
    also: ["S04's kept clip was made from this still: it will need redoing."] }, project, names);
  assert.equal(s.lines[1], "S04's kept clip was made from this still: it will need redoing.");
});

test("an Undo note goes when its entry is restored or emptied from the bin page", async () => {
  install(async () => ({ ok: true }));
  const { dropUndo } = await import("../../web/ads/bin.js");
  const root = document.createElement("div");
  const mk = (attr, v) => { const t = document.createElement("div"); t.className = "ads-toast"; t.setAttribute(attr, v); root.append(t); return t; };
  mk("data-entry", "a"); mk("data-entry", "b"); mk("data-studio-entry", "a");
  dropUndo(root, ["a"]);
  assert.deepEqual([...root.children].map((t) => t.getAttribute("data-entry") || "studio:" + t.getAttribute("data-studio-entry")), ["b", "studio:a"]);
  dropUndo(root, ["a"], "studio");
  assert.equal(root.children.length, 1);
});

test("a delete that is off looks off, and hover keeps the warn ink", () => {
  const css = readFileSync(new URL("../../web/ads/ads.css", import.meta.url), "utf8");
  assert.match(css, /\.ads-btn\.is-danger:not\(:disabled\), \.ads-menu button\.is-danger \{ color: var\(--warn\); \}/);
  assert.match(css, /\.ads-btn\.is-danger:hover:not\(:disabled\) \{ color: var\(--warn\); \}/);
  const off = css.indexOf(".ads-btn.is-danger:disabled {");
  assert.ok(off > css.indexOf(".ads-btn.is-quiet:disabled") && /color: var\(--ink-3\)/.test(css.slice(off, off + 120)));
});

test("a project card's More menu says it is a menu, and Escape or a press outside closes it", () => {
  const src = readFileSync(new URL("../../web/ads/main.js", import.meta.url), "utf8");
  assert.match(src, /more\.setAttribute\("aria-haspopup", "menu"\)/);
  assert.match(src, /more\.setAttribute\("aria-expanded", "false"\)/);
  assert.match(src, /e\.key === "Escape"\) \{ e\.preventDefault\(\); e\.stopPropagation\(\); closeCardMenus\(true\)/);
  assert.match(src, /if \(!card\.contains\(e\.target\)\) closeCardMenus\(\)/);
  assert.doesNotMatch(src, /"aria-label": `Open \$\{title\}`/);  // the card's own words name it
  assert.match(src, /\.ads-toast\[data-studio-entry\]"\)\.forEach\(\(x\) => x\.remove\(\)\)/);  // a film's Undo stays on the Projects page
});
