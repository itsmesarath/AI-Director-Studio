// AI Director Studio: the app shell and its views (milestone 1: read-only, except New project and Bring in).
// No side effects on import; open(mount) starts it. Opening, clicking through and leaving never queue, save or generate.
import { h, icon, btn, pill, empty, field, seconds, STATE_WORD, notePlace, restorePlace, askDrops } from "./ui.js";
import { dropsToAsk, noteKind, NOT_CHANGED } from "./guard_logic.js";
import { runChecks, tour } from "./selfcheck.js";
import {openAgent} from "./command_center.js";
import {visualDevelopment} from "./visual_development.js";
import {dotButton} from "./director_mark.js";
import { itemInspector, newItem, libraryState, baseOf, members, joinFolder, addVersion, openWordNotes } from "./library.js";
import { noteCount } from "./words_logic.js";
import { storyView, openHeld, openLook } from "./story.js";
import { shotInspector, editShot, prepareRetake, reviewView, shotState as shotUi } from "./shot.js";
import { rainStates } from "./rain.js";
import { cutView, cutState, joinControl } from "./cut.js";
import { keepPrompter, closePrompter, prompterState } from "./prompter.js";
import { openSettings } from "./settings.js";
import { modelCenter } from "./model_center.js";
import { makeAll, directAll } from "./auto.js";
import { makeAllLabel, directLabel, jobChip, arrivedWord, directWord, lineWord } from "./auto_logic.js";
import { openSizes, sizesLabel } from "./sizes.js";
import { runChanges, arrivalOf, viewsWord, runLabel as runName, keepWatching, friendly, tally, silent, SILENT_WORD, TOAST_MAX, toastStays, failedWord } from "./runs_logic.js";
import { pollEvery, runSignature } from "./poll_logic.js";
import { restoreWord, extraWord, importNotesLine } from "./page_logic.js";
import { keyAction, stopsAtTheDoor } from "./keys_logic.js";
import { budgetLines, rowTime } from "./budget_logic.js";
import { addShot, copyProject, openUpgrade, filmOpened } from "./film.js";
import { openSheet } from "./turn.js";
import { laterWord } from "./film_logic.js";
import { NOT_FOR, notForTitle } from "./craft_logic.js";
import { sceneNotesDialog } from "./why.js";
import { SCENE_NOTES, SCENE_NOTES_TITLE, WHY_LABEL, sceneLine, purposeLine } from "./why_logic.js";
import { openDelete, deleteProject, openBin, openStudioBin, deleteButton } from "./bin.js";

import { directorView } from "./director.js";
import { studioView, stepFrame, findShot, continuityReview, openReviewedShot } from "./studio.js";
import { applyDesign, chooseDesign, horizontal, savedDesign } from "./themes.js";

import {animCodeView} from "./animcode.js";
const TABS = [["story", "Story"], ["library", "Library"], ["board", "Board"], ["cut", "Cut"], ["animcode","AnimCode"]];
const KIND_WORD = { place: "Places", person: "People", object: "Objects", voice: "Voices" };
const KIND_ICON = { place: "place", person: "person", object: "object", voice: "voice" };
const JOIN = { cut: ["bar", "Cut: a new shot"], motion: ["right", "Carries motion from the clip before"], motion_sound: ["rights", "Carries motion and sound from the clip before"] };
const CARD = { small: 120, medium: 168, large: 224 };

const S = { root: null, view: "projects", tab: "board", name: null, data: null, projects: null, sel: null, insp: true, drawer: false, menu: false,
  filter: "all", libKind: "all", card: "medium", page: null, seen: {}, embedded: false, onclose: null,
  runs: [], live: {}, fresh: null, timer: null, review: null, rkeys: null,
  known: false, syncing: false, paused: false, fails: 0, silentNote: null, jobTick: 0, shown: null, inspKey: null, stop: null,
  held: [], planOut: false, planTick: 0, asked: false, workKey: null, left: {},
  listeners: { directing: new Set(), making: new Set() } };

// ---------------------------------------------------------------- server
// One request. A request that gets no answer at all says so in plain words (`offline`); an answer that is not the
// Studio's own (`bare`: no such route on this server) carries its status, so a caller can tell the two apart.
// A refusal keeps what the server sent beside its sentence (`more`): a press made on an old price is told the AI chosen now.
async function ask(path, opts) {
  let r;
  try { r = await fetch(path, opts); } catch (e) { throw Object.assign(new Error(friendly(e, S.embedded)), { offline: true }); }
  let bare = false;
  const j = await r.json().catch(() => { bare = true; return { ok: false, error: `The server answered ${r.status}` }; });
  if (!j.ok) throw Object.assign(new Error(j.error || "Something went wrong"), { status: r.status, bare, more: bare ? {} : j });
  return j;
}
async function get(path) {
  try { return await ask(path); }
  catch (e) {
    if (!e.offline && !e.bare) throw e;
    await new Promise(resolve => setTimeout(resolve, 450));
    return ask(path);
  }
}
const send = (path, body) => ask(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
// Every change a page posts goes through here. A change that would stop words the owner chose from being used is refused
// by the server with `drops` (Phase 2, step 2): the band asks (askDrops), and the same request goes again with use:
// "fields" only on Change it. Don't change it ends the request with NOT_CHANGED, so the screen says nothing was changed,
// and the film is read again first, so a control that already shows the change (a select, a tick) shows the film as it
// is. Change it sends the drops the band showed with it: when more would stop being used by then, the band is shown again
// with all of them. Save the shot asks in its own band, inside its dialog.
async function post(path, body) {
  let sent = body;
  for (;;) {
    try { return await send(path, sent); } catch (e) {
      const drops = dropsToAsk(path, e, sent);
      if (!drops) throw e;
      if (!(await askDrops(dialog, drops))) {
        if (S.view === "app" && S.name) await reload();
        throw Object.assign(new Error(NOT_CHANGED), { status: 409, declined: true });
      }
      // `seen`: what the band showed. Words that would stop being used by now and were not on it are asked about again.
      sent = { ...body, use: "fields", seen: drops };
    }
  }
}
const media = (rel, w) => `/ads/api/media?project=${encodeURIComponent(S.name)}&path=${encodeURIComponent(rel)}${w ? "&w=" + w : ""}`;

// ---------------------------------------------------------------- small helpers
// A note at the foot of the page. One that reports a fault, or carries a button, stays until it is dismissed;
// the rest go after five seconds. At most four are shown: the oldest makes room.
// A note with a button raised inside a project belongs to that project (its button acts on ids of that film): it is
// marked with the project's name, and it goes when the project is left.
function toast(text, kind, action) {
  if (!S.root) return;
  kind = noteKind(text, kind);  // Don't change it is the owner's choice: never shown as a fault
  const box = S.root.querySelector(".ads-toasts");
  const stays = toastStays(kind, action);
  // a note with a button is on the page once: raised again with the same words (a film opened a second time), the one
  // that is there makes way for the new one, whose button acts on the page as it is now
  if (action) for (const old of [...box.children]) if (old.querySelector("button") && noteWords(old) === String(text)) old.remove();
  const t = h("div", { cls: "ads-toast", "data-kind": kind || "info", role: "status", "data-project": action && S.view === "app" ? S.name : null }, h("span", { cls: "grow" }, text),
    action ? btn(action[0], { quiet: true, onclick: () => { t.remove(); action[1](); } }) : null,
    stays ? btn("", { quiet: true, icon: "x", title: "Dismiss this note", onclick: () => t.remove() }) : null);
  box.append(t);
  while (box.children.length > TOAST_MAX) box.firstElementChild.remove();
  if (!stays) setTimeout(() => t.remove(), 5000);
  return t;
}
const noteWords = (t) => { const w = t.querySelector(".grow"); return w ? w.textContent : ""; };
function closeLayers() { S.menu = false; S.drawer = false; closeCardMenus(); S.root.querySelectorAll(".ads-dialog-bg").forEach((x) => x.remove()); }
// A project card's More menu: Escape or a press outside it closes it (Escape puts the focus back on More).
let cardMenuOff = null;
function closeCardMenus(refocus) {
  if (cardMenuOff) { cardMenuOff(); cardMenuOff = null; }
  if (!S.root) return;
  S.root.querySelectorAll(".ads-proj .ads-menu").forEach((x) => x.remove());
  S.root.querySelectorAll(".ads-proj .more[aria-expanded='true']").forEach((b) => { b.setAttribute("aria-expanded", "false"); if (refocus) b.focus(); });
}
function openCardMenu(card, more) {
  more.setAttribute("aria-expanded", "true");
  const key = (e) => { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeCardMenus(true); } };
  const press = (e) => { if (!card.contains(e.target)) closeCardMenus(); };
  document.addEventListener("keydown", key, true);
  document.addEventListener("mousedown", press, true);
  cardMenuOff = () => { document.removeEventListener("keydown", key, true); document.removeEventListener("mousedown", press, true); };
}
// opts.stay: a dialog that shows something paid for (a plan). A press beside it does not close it, and the focus is on
// the dialog itself, not on its first button, so Enter or Space pressed after a long wait does not press Cancel.
function dialog(title, body, actions, opts = {}) {
  const box = h("div", { cls: "ads-dialog", role: "dialog", "aria-label": title, tabindex: opts.stay ? -1 : null }, h("h2", { cls: "t-section" }, title), body, h("div", { cls: "actions" }, actions));
  const bg = h("div", { cls: "ads-dialog-bg", onmousedown: (e) => { if (e.target === bg && !opts.stay) bg.remove(); } }, box);
  S.root.querySelector(".ads-main").append(bg);
  if (opts.stay) box.focus({ preventScroll: true }); else bg.querySelector("input, button")?.focus();
  return bg;
}
function approvedFile(item) {
  const v = (item.versions || []).find((x) => x.n === item.approved && x.file);
  return v ? v.file : null;
}
function newestFile(item) {
  const v = (item.versions || []).filter((x) => x.file).sort((a, b) => b.n - a.n)[0];
  return v ? v.file : null;
}
const active = () => S.runs.filter((r) => r.status === "queued" || r.status === "running");
const running = (id) => active().some((r) => r.target && r.target.id === id);
const reviewing = () => S.view === "app" && S.tab === "board" && S.review != null && !S.page;
function shotState(sid) {
  const st = S.data.states.stills[sid], cl = S.data.states.clips[sid];
  return st.state !== "approved" ? { stage: "Still", ...st } : { stage: "Clip", ...cl };
}
const words = (k) => { const t = String(k || "").replace(/_/g, " ").toLowerCase(); return t ? t[0].toUpperCase() + t.slice(1) : ""; };
function where(sc) { const a = words(sc.place), b = words(sc.light); return a && b && a !== b ? `${a}, ${b.toLowerCase()}` : a || b; }
// Show the approved ingredients on empty cards without presenting them as finished frames.
function referencePreview(sh, framing) {
  const lib = S.data.project.library;
  const refs = (sh.uses || []).map(u => lib[u.item]).filter(it => it && approvedFile(it));
  if (!refs.length) return null;
  const base = refs.find(it => it.kind === "place") || refs[0];
  return h("span", { cls: "pic ads-refs", title: "Approved references for this shot. The still has yet to be made." },
    h("img", { cls: "location", src: media(approvedFile(base), 480), alt: "", loading: "lazy" }),
    h("span", { cls: "ref-label" }, "References"),
    h("span", { cls: "ref-line" }, refs.filter(it => it !== base).slice(0, 4).map(it =>
      h("img", { src: media(approvedFile(it), 96), alt: it.name, title: it.name, loading: "lazy" }))),
    h("span", { cls: "ref-lens" }, framing || "Still pending"));
}

function shotPicture(sh) {
  const vs = (sh.still.versions || []).filter((x) => x.file);
  const v = vs.find((x) => x.n === sh.still.approved) || vs.sort((a, b) => b.n - a.n)[0];
  return v ? v.file : null;
}
const runLabel = (r) => runName(r, S.data && S.data.names);

// ---------------------------------------------------------------- header
function header() {
  const inApp = S.view === "app";
  const d = S.data;
  const first = inApp && d ? d.first : null;
  const left = inApp && d ? d.summary.left : 0;
  const el = h("header", { cls: "ads-header" },
    h("span", { cls: "ads-brand" }, h("span", { cls: "ads-brandmark", "aria-hidden": "true" }, icon("aperture",30)), h("span", { cls: "word" }, "AI Director Studio")),
    inApp ? btn(d.project.title || S.name, { quiet: true, icon: "folder", title: "All projects", onclick: () => go("projects") }) : null,
    inApp ? h("span", { cls: "ads-save t-meta", title: "Nothing here has changed since it was opened" }, h("i"), h("span", {}, "Up to date")) : null,
    h("span", { style: { flex: "1" } }),
    inApp ? dotButton("",()=>openAgent(ctx)) : null,
    inApp && d.project.scenes.length ? h("button",{type:"button",cls:"ds-find cr-open",title:"Review continuity",onclick:()=>continuityReview(ctx)},
      icon("layers",16),h("span",{},"Continuity")) : null,
    inApp && d.project.scenes.length ? h("button",{type:"button",cls:"ds-find",title:"Find a shot (Ctrl+K)",onclick:()=>findShot(ctx)},
      icon("find",16),h("span",{},"Find shot"),h("kbd",{},"Ctrl K")) : null,
    inApp ? h("button", { cls: "ads-run", type: "button", title: "Open the run list (Q)", onclick: () => { S.drawer = !S.drawer; S.menu = false; render(); } },
      h("span", { cls: "dot" }), h("span", { cls: "txt" }, "Nothing running"), h("span", { cls: "bar", hidden: true }, h("b"))) : null,
    inApp && !(S.page==="director"&&S.directorTab==="Command Center") ? (first
      ? next(first.label, first.optional ? "Nothing the film needs is ready. This Library picture is one no shot uses yet (N)" : `${left} things left. Go to the next one (N)`, () => goNext())
      : !d.project.scenes.length
        ? next("Plan the story", "This project has no shots yet. Go to Story (1)", () => setTab("story"))
        : Object.assign(btn(left ? "Next: nothing is ready" : "All done", { disabled: true, title: left ? "Everything left is waiting on something else" : "Nothing is left to do" }), { className: "ads-btn ads-next" })) : null,
    btn("", { quiet:true, icon:"palette", title:"Themes", onclick:themes }),
    btn("", { quiet: true, icon: S.menu?"x":"menu", title: "Menu", onclick: () => { S.menu = !S.menu; S.drawer = false; render(); } }));
  const trigger=el.querySelector('[title="Menu"]');
  trigger?.setAttribute("aria-expanded",String(!!S.menu));
  trigger?.setAttribute("aria-haspopup","menu");
  if (!S.root.querySelector(".ads-brandmark")) el.querySelector(".ads-brandmark").classList.add("is-opening");
  el.querySelectorAll(".ads-btn.is-quiet .ellipsis").forEach((x) => { x.parentElement.classList.add("ads-project"); x.parentElement.append(icon("down",14)); });
  return el;
}
// the Next control: the word, then what it is, in full where there is room
function next(label, title, fn) {
  return h("button", { cls: "ads-btn is-main ads-next", type: "button", title, onclick: fn },
    h("span", { cls: "eyebrow" }, "Next"), h("span", { cls: "ellipsis" }, label[0].toUpperCase() + label.slice(1)), icon("right", 14));
}
// the four steps: frames on a strip of film down the left edge, each saying what is left in it
function rail() {
  if (S.view !== "app" || !S.data) return null;
  const d = S.data, sm = d.summary;
  const leftAt = { story: d.project.scenes.length ? 0 : 1, library: sm.library.of - sm.library.done + ((sm.sheets || {}).left || 0),  // and the sheets the film setting asks for
    board: sm.stills.of - sm.stills.done + sm.clips.of - sm.clips.done, cut: null };
  return h("nav", { cls: "ads-rail", role: "tablist", "aria-label": "Production tools", "aria-orientation": horizontal(S)?"horizontal":"vertical" },
    h("button", { cls: "ads-tab", role: "tab", type: "button", "data-tab":"studio", "aria-selected":String(S.page==="studio"),
      onclick:()=>{closeLayers(); S.page="studio"; S.review=null; render();} }, icon("stage",22), h("span",{cls:"lab"},"Studio")),
    h("button", { cls: "dir-home", type: "button", "aria-pressed": String(S.page === "director"), title: "Director dashboard",
      onclick: () => { closeLayers(); S.page = "director"; S.directorTab="Command Center"; S.review = null; render(); S.root.querySelector(".ads-work").scrollTop=0; } }, icon("grid", 18), "Director"),
    TABS.map(([id, label], i) => {
    const n = leftAt[id];
    return h("button", { cls: "ads-tab", role: "tab", type: "button", "aria-selected": String(!S.page && S.tab === id), "data-tab": id,
      "aria-label": `${label}: step ${i + 1} of ${TABS.length}` + (n ? `, ${n} left` : n === 0 ? ", nothing left" : ""),
      title: `${label} (${i + 1})` + (n ? `: ${n} left to do` : n === 0 ? ": nothing left to do" : ""), onclick: () => setTab(id) },
      icon(["script","image","film","cut","code"][i],20), h("span", { cls: "lab" }, label),
      h("span", { cls: "left" }, n ? `${n} left` : n === 0 ? [icon("check", 14), "Done"] : " "));
  }));
}
function paintRail() {
  const old = S.root.querySelector(".ads-rail"), now = rail();
  if (old && now) old.replaceWith(now);
}
function themes() {
  if(S.root.querySelector(".ads-dialog-bg")) return;
  if(S.root.querySelector(".ds-menu") || S.drawer || S.desk?.playing) {
    S.menu=false; S.drawer=false;
    if(S.desk) S.desk.playing=false;
    render();
  }
  const shots=Object.values(S.data?.project?.shots||{});
  const images=shots.filter(sh=>sh.still).map(shotPicture).filter(Boolean).slice(0,12).map(file=>media(file,192));
  if(!images.length && S.view==="projects") {
    for(const p of (S.projects||[]).filter(p=>p.poster).slice(0,12)) {
      images.push("/ads/api/media?"+new URLSearchParams({project:p.name,path:p.poster,w:240}));
    }
  }
  chooseDesign(ctx,images);
}

function menu() {
  const film=S.view==="app" ? S.data?.project : null;
  const shots=Object.values(film?.shots||{});
  const covers=shots.filter(x=>x.still).map(shotPicture).filter(Boolean).slice(0,3);
  const item=(ic,label,fn,key,checked)=>h("button",{
    type:"button",role:checked==null?"menuitem":"menuitemcheckbox","aria-checked":checked==null?null:String(checked),
    onclick:()=>{S.menu=false;fn();}
  },icon(ic,18),h("span",{},label),key?h("kbd",{},key):checked!=null?h("i",{cls:"ds-toggle"}):null);
  return h("div",{cls:"ads-menu ds-menu",role:"menu","aria-label":"Studio menu",onkeydown:menuKeys},
    h("div",{cls:"ds-menu-cover"},
      h("div",{cls:"ds-print"},covers.length?covers.map(file=>h("img",{src:media(file,160),alt:""})):icon("aperture",36)),
      h("div",{cls:"ds-info"},h("b",{cls:"ellipsis"},film?.title||S.name||"AI Director Studio"),
        h("small",{},film?film.scenes.length+" scenes   ·   "+shots.length+" shots   ·   "+seconds(shots.reduce((a,x)=>a+Number(x.length_s||0),0)):"Projects on this computer"))),
    item("folder","All projects",()=>go("projects")),
    film && S.data.upgrade?.count ? item("check","Bring this film up to date",()=>{render();openUpgrade(ctx);}) : null,
    shots.length ? item("find","Find shot",()=>findShot(ctx),"Ctrl K") : null,
    shots.length ? item("layers","Continuity review",()=>continuityReview(ctx)) : null,
    film ? item("trash","Project bin",()=>{render();openBin(ctx);}) : S.studioBin?item("trash","Studio bin",()=>{render();openStudioBin(ctx);}):null,
    h("hr"),h("p",{cls:"cap"},"Workspace"),
    item("sliders","Settings",()=>{render();openSettings(ctx);}),
    item("keys","Keyboard shortcuts",()=>{render();showKeys();},"?"),
    film && !S.page ? item("panel",S.insp?"Hide inspector":"Show inspector",()=>{S.insp=!S.insp;render();},"[") : null,
    item("palette","Themes",themes),
    item("motion","Reduce motion",()=>{
      const reduced=S.root.toggleAttribute("data-reduce-motion");
      try { localStorage.setItem("ads.reduce",String(reduced)); } catch {}
      render();
    },null,S.root.hasAttribute("data-reduce-motion")),
    h("hr"),h("p",{cls:"cap"},"Diagnostics"),
    item("grid","Component sheet",()=>{S.page="sheet";render();}),
    item("shield","Check the interface",()=>checkInterface()),
    S.embedded?item("x","Back to the ComfyUI graph",()=>close()):null);
}
function menuKeys(e) {
  if(!["ArrowUp","ArrowDown","Home","End"].includes(e.key)) return;
  e.preventDefault();
  const items=[...e.currentTarget.querySelectorAll("button:not(:disabled)")];
  const n=items.indexOf(e.target);
  items[e.key==="Home"?0:e.key==="End"?items.length-1:(n+(e.key==="ArrowUp"?-1:1)+items.length)%items.length]?.focus();
}

// ---------------------------------------------------------------- projects
function projectsView() {
  const ps = S.projects || [];
  const actions = [btn("New project", { main: true, icon: "plus", onclick: newProject }), btn("Bring in an old project", { icon: "bringin", onclick: bringIn }),
    !ps.length?btn("Model Center",{icon:"sliders",onclick:()=>modelCenter(ctx,null,()=>{})}):null,
    ps.some((p) => !p.error) ? btn("Make a copy", { icon: "folder", title: "A copy of a film under a new name, to try a change on. The original is only read.", onclick: () => copyProject(ctx) }) : null,
    S.studioBin ? btn("Bin", { quiet: true, title: "Whole films that were deleted: restore one, or empty the bin", onclick: () => openStudioBin(ctx) }) : null];
  if (!ps.length) {
    return h("div", { cls: "ads-page is-in" }, empty("projects", "Start your first film", "A project holds the script, the pictures you approve, every clip and the cut. Start a new one, or bring in a copy of a Continuity Studio project.",
      h("div", { style: { display: "flex", flexWrap:"wrap", gap: "8px" } }, actions)));
  }
  return h("div", { cls: "ads-page is-in" },
    h("div", { cls: "ads-pagehead" }, h("div", { cls: "grow" }, h("h1", { cls: "t-title" }, "Projects"), h("p", { cls: "t-meta" }, `${ps.length} project${ps.length === 1 ? "" : "s"} on this computer`)), actions),
    h("div", { cls: "ads-projects" }, ps.map((p, i) => {
      if (p.error) return brokenProject(p, i);
      const s = p.summary, total = s ? s.library.of + s.stills.of + s.clips.of : 0;
      // a group: the card's own button opens the film; More beside it holds Delete (a menu cannot sit inside a button)
      const title = p.title || p.name;
      const more = btn("", { quiet: true, icon: "more", label: `More for ${title}`, title: `More for ${title}`, onclick: () => {
        const open = card.querySelector(".ads-menu");
        closeCardMenus();
        if (open) return;
        const item = h("button", { type:"button", role:"menuitem", onclick:()=>{closeCardMenus();openProject(p.name);} },icon("folder"),"Open project");
        const move = h("button", { type:"button", role:"menuitem", cls:"is-danger", onclick:async()=>{
          closeCardMenus();
          more.disabled=true;card.querySelector(".open").disabled=true;
          try { await deleteProject(ctx,p); } finally { more.disabled=false;card.querySelector(".open").disabled=false; }
        } },icon("trash"),"Move to Bin");
        card.append(h("div", { cls: "ads-menu", role: "menu", "aria-label": `More for ${title}`, onkeydown:menuKeys },item,h("hr"),move));
        openCardMenu(card, more);
        item.focus();
      } });
      more.classList.add("more");
      more.setAttribute("aria-haspopup", "menu");
      more.setAttribute("aria-expanded", "false");
      const card = h("div", { cls: "ads-proj ads-card is-in is-group", role: "group", "aria-label": title, vars: { "--i": i }, style: { width: "auto" } },
        h("button", { cls: "open", type: "button", onclick: () => openProject(p.name) },
          h("span", { cls: "poster" }, p.poster ? h("img", { src: `/ads/api/media?project=${encodeURIComponent(p.name)}&path=${encodeURIComponent(p.poster)}&w=240`, alt: "", loading: "lazy" }) : icon("film", 24)),
          h("span", { cls: "body" }, h("span", { cls: "t-card ellipsis" }, title),
            h("span", { cls: "t-meta" }, `${p.shots} shot${p.shots === 1 ? "" : "s"} · ${seconds(p.seconds)} · ${p.aspect}`),
            s ? h("span", { cls: "t-meta dimmer" }, s.left ? `${s.left} things left` : "Finished") : null,
            s ? h("span", { cls: "ads-meter", role: "img", "aria-label": `${total - s.left} of ${total} done` }, h("b", { style: { transform: `scaleX(${total ? (total - s.left) / total : 0})` } })) : null)),
        more);
      return card;
    })));
}
// A project whose file cannot be read. It is not opened; it is shown with what is wrong and, when a backup can be
// read, one press that puts the newest backup in place. Nothing is deleted: the file that cannot be read is kept.
function brokenProject(p, i) {
  const w = restoreWord(p), why = h("span", { cls: "t-meta" });
  const back = w.button ? btn(w.button, { main: true, title: "The newest backup that can be read is put in place. The file that cannot be read is kept in the project's backups folder.", onclick: async () => {
    back.disabled = true; why.textContent = "";
    try {
      const r = (await post("/ads/api/project/restore", { name: p.name })).restored;
      await go("projects");
      toast(r.note, "info", ["Open it", () => openProject(p.name)]);
    } catch (e) { back.disabled = false; why.textContent = e.message; why.style.color = "var(--warn)"; }
  } }) : null;
  return h("div", { cls: "ads-proj ads-card is-in is-broken", role: "group", "aria-label": `${p.title || p.name}: this project cannot be read`, vars: { "--i": i }, style: { width: "auto" } },
    h("span", { cls: "poster" }, icon("alert", 24)),
    h("span", { cls: "body" }, h("span", { cls: "t-card ellipsis" }, p.title || p.name), h("span", { cls: "t-meta" }, w.text), back, why));
}
function newProject() {
  const name = h("input", { placeholder: "The Last Ferry", maxlength: 64, "aria-label": "Project name" });
  const aspect=h("select",{"aria-label":"Film format"},h("option",{value:"9:16"},"Portrait · 9:16"),h("option",{value:"16:9"},"Landscape · 16:9"));
  const why = h("span", { cls: "ads-why grow" });
  async function create(direct){
    if(go2.disabled)return;
    go2.disabled=develop.disabled=true;
    try {
      const j=await post("/ads/api/project/new",{name:name.value.trim(),title:name.value.trim(),aspect:aspect.value});
      d.remove();await openProject(j.name);
      if(S.name===j.name&&S.view==="app"){
        if(direct)visualDevelopment(ctx);else toast("Project created");
      }
    }catch(e){why.textContent=e.message;go2.disabled=develop.disabled=false;}
  }
  const go2=btn("Create project",{onclick:()=>create(false)});
  const develop=btn("Create & direct",{main:true,onclick:()=>create(true)});
  const d=dialog("New project",h("div",{cls:"art-field"},
    field("Name",name,"Letters, numbers, spaces, - and _. It becomes the folder name."),
    field("Film format",aspect,"Create & direct opens the AI screenplay and visual development workspace.")),
    [why,btn("Cancel",{quiet:true,onclick:()=>d.remove()}),go2,develop]);
}
function importNotes(notes) {
  const d = dialog("What changed on the way in", h("div", { style: { display: "grid", gap: "8px" } },
    h("p", { cls: "t-meta" }, "The old project is only read: it keeps its words whole. These notes are kept with this project."),
    h("ul", { cls: "ads-list ads-scroll", style: { maxHeight: "50vh" } }, notes.map((n) => h("li", {}, h("span", {}, n))))),
  [btn("Close", { main: true, onclick: () => d.remove() })]);
}
async function bringIn() {
  let old = [];
  try { old = (await get("/ads/api/old_projects")).old; } catch (e) { return toast(e.message, "bad"); }
  if (!old.length) return toast("No Continuity Studio projects were found to bring in.");
  let pick = old[0].file;
  const name = h("input", { value: pick.replace(/\.json$/i, "").replace(/[^A-Za-z0-9_\- ]/g, "_"), maxlength: 64, "aria-label": "Name for the copy" });
  const list = h("div", { cls: "ads-pick ads-scroll" }, old.map((o) => h("button", { type: "button", "aria-pressed": String(o.file === pick), onclick: (e) => {
    pick = o.file; list.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget)));
    name.value = pick.replace(/\.json$/i, "").replace(/[^A-Za-z0-9_\- ]/g, "_");
  } }, h("span", { cls: "ellipsis" }, o.title), h("span", { cls: "t-meta" }, `${o.scenes} scenes · ${o.shots} shots · ${o.library} pictures`))));
  const why = h("span", { cls: "ads-why grow" }, "The old project is only read. Nothing in it changes.");
  const d = dialog("Bring in an old project", h("div", { style: { display: "grid", gap: "16px" } }, list, field("Name for the copy", name)),
    [why, btn("Cancel", { quiet: true, onclick: () => d.remove() }), btn("Bring in a copy", { main: true, onclick: async () => {
      try {
        const j = await post("/ads/api/import", { file: pick, name: name.value.trim() });
        d.remove(); await openProject(name.value.trim());
        const r = j.report;
        toast(`Brought in ${r.scenes} scenes, ${r.shots} shots and ${r.files_copied} pictures.${r.files_missing.length ? ` ${r.files_missing.length} picture files were not found.` : ""}`);
        // labels taken out, a sound cut to what a shot holds: one note that stays, and the list on a press (kept in the project too)
        if ((r.notes || []).length) toast(importNotesLine(r.notes.length), "info", ["Read them", () => importNotes(r.notes)]);
      } catch (e) { why.textContent = e.message; }
    } })]);
}

// ---------------------------------------------------------------- workspaces
function pagehead(title, sub, right) {
  return h("div", { cls: "ads-pagehead" }, h("div", { cls: "grow" }, h("h1", { cls: "t-title" }, title), sub ? h("p", { cls: "t-meta" }, sub) : null), right || null);
}
function chips(options, value, set) {
  return h("div", { cls: "ads-filters", role: "group" }, options.map(([id, label]) => h("button", { cls: "ads-chip", type: "button", "aria-pressed": String(value === id),
    onclick: () => { set(id); renderWork(false); } }, label)));
}
function picture(rel, alt, hintIcon, hintText, develop) {
  return h("span", { cls: "pic" }, rel ? h("img", { src: media(rel, 480), alt, loading: "lazy", decoding: "async", cls: develop ? "develop" : null })
    : h("span", { cls: "hint" }, icon(hintIcon, 24), hintText));
}
function select(kind, id) { S.sel = { kind, id }; S.insp = true; renderWork(false); renderInspector(true); }

function boardView(animate) {
  const d = S.data, p = d.project;
  if (!p.scenes.length) return h("div", { cls: "ads-page is-in" }, empty("board", "No shots yet", "The Board shows every shot of the film in order, with its picture and then its clip. Plan the shots in Story first.", btn("Go to Story", { main: true, onclick: () => setTab("story") })));
  const total = Object.values(p.shots).reduce((a, s) => a + Number(s.length_s || 0), 0);
  const count = Object.keys(p.shots).length;
  const canPreview = Object.values(p.shots).some((s) => !s.kept && s.still?.approved);
  const want = (sid) => { const s = shotState(sid).state; return S.filter === "all" || (S.filter === "review" ? s === "draft" : s === S.filter); };
  let i = 0;
  const body = p.scenes.map((sc) => {
    const ids = sc.shots.filter(want);
    if (!ids.length) return null;
    const done = sc.shots.filter((sid) => d.states.clips[sid].state === "approved").length;
    const secs = sc.shots.reduce((a, sid) => a + Number(p.shots[sid].length_s || 0), 0);
    return h("section", { cls: "ads-scene", "aria-label": `Scene ${sc.id}` }, h("div", { cls: "ads-band" }, h("h2", { cls: "t-card" }, `Scene ${sc.id}`), h("span", { cls: "t-meta ellipsis", title: where(sc) }, [where(sc), seconds(secs)].filter(Boolean).join(" · ")),
      h("span", { cls: "t-meta count", title: `${done} of ${sc.shots.length} clips kept` }, `${done}/${sc.shots.length}`),
      // Scene notes (plan section 25, step 7b): what the scene is for, the turn and its colour; said under the strip when written
      btn("", { quiet: true, icon: "pen", title: SCENE_NOTES_TITLE, label: `${SCENE_NOTES} for scene ${sc.id}`, onclick: () => sceneNotesDialog(ctx, sc) }),
      deleteButton("", () => openDelete(ctx, "scene", { scene: sc.id }, () => { if (S.sel?.kind === "shot" && sc.shots.includes(S.sel.id)) S.sel = null; }), `Delete scene ${sc.id}`)),
    sceneLine(sc) ? h("p", { cls: "t-meta ads-scenewhy", "data-part": "scene-line" }, sceneLine(sc)) : null,
    h("div", { cls: "ads-grid" }, ids.map((sid, n) => {
      const sh = p.shots[sid], st = shotState(sid), j = JOIN[sh.join] || JOIN.cut;
      const cut0 = (sh.cuts || [])[0];
      const refs = !shotPicture(sh) && !d.states.stills[sid].not_needed && referencePreview(sh, cut0?.framing);
      const card = h("button", { cls: "ads-card" + (animate && i < 12 ? " is-in" : ""), type: "button", vars: { "--i": i++ }, "aria-current": String(S.sel?.kind === "shot" && S.sel.id === sid),
        "aria-label": `${sid}, ${sh.title || sh.action || "shot"}, ${st.stage} ${STATE_WORD[st.state]}`, onclick: () => select("shot", sid) },
        refs || picture(shotPicture(sh), "", d.states.stills[sid].not_needed ? "right" : "image", d.states.stills[sid].not_needed ? (d.states.stills[sid].refs ? "Made from reference pictures" : d.states.stills[sid].prev ? `Opens on the last frame of ${d.states.stills[sid].prev}` : "Carries on from the clip before") : cut0 ? String(cut0.framing || "").replace(/\s+/g, " ") : "No still yet", S.fresh?.shot === sid && S.fresh.kind !== "layout"),
        h("span", { cls: "id" }, h("span", {}, sid), h("span", {}, seconds(sh.length_s))),
        h("span", { cls: "name" }, sh.title || sh.action || "Untitled shot"),
        h("span", { style: { display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" } }, pill(running(sid) ? "running" : st.state, `${st.stage}: ${STATE_WORD[st.state]}`), h("span", { cls: "t-meta" }, st.stage),
          // words from Direct every shot wait in Edit the shot, written for the shot as it is now (plan section 25, step 6)
          (d.words_waiting || []).includes(sid) ? pill("words", "Words from Direct every shot wait in Edit the shot. Nothing is used until you put them in.") : null));
      return [n ? h("span", { cls: "ads-join" + (sh.join !== "cut" ? " is-carry" : ""), title: j[1], role: "img", "aria-label": j[1] }, icon(j[0], 12)) : null, card];
    })));
  });
  return h("div", { cls: "ads-page" + (animate ? " is-in" : ""), vars: { "--card-w": CARD[S.card] + "px" } },
    pagehead("Board", `${count} shot${count === 1 ? "" : "s"} · ${seconds(total)} · ${d.summary.left} left`,
      [canPreview ? btn("Preview animatic", { icon: "film", title: "Check pacing with approved stills and kept clips. No rendering required.",
        onclick: () => { S.previewFilm = S.name; setTab("cut"); } }) : null,
      btn("Add a shot", { icon: "plus", title: "A new shot after the selected one, or at the end of a scene. Nothing is made.", onclick: () => addShot(ctx) }),
      h("div", { style: { display: "flex", gap: "4px" }, role: "group", "aria-label": "Card size" }, Object.keys(CARD).map((k) => h("button", { cls: "ads-chip", type: "button", "aria-pressed": String(S.card === k),
        onclick: () => { S.card = k; renderWork(false); } }, k[0].toUpperCase() + k.slice(1))))]),
    chips([["all", "All"], ["missing", "Missing"], ["review", "To review"], ["needs_redoing", "Needs redoing"]], S.filter, (v) => (S.filter = v)),
    body.some(Boolean) ? h("div", { cls: "ads-scenes" }, body) : h("p", { cls: "t-body dim", style: { padding: "48px 0" } }, "No shot is in this state."));
}

function libraryView(animate) {
  const d = S.data, p = d.project;
  const items = Object.values(p.library);
  const pending = d.planning || d.plan_waiting ? h("section", { cls: "ads-prov", role: "status", style: { marginBottom: "16px" } },
    h("p", { cls: "t-body" }, d.planning ? "AI planning is in progress. The Library will update when you accept the plan."
      : "Your AI plan is ready. Choose Use this plan after reviewing it to load its characters, places, objects and shots."),
    d.planning ? null : btn("Review AI plan", { main: true, onclick: () => { setTab("story"); openHeld(ctx); } })) : null;
  if (!items.length && pending) return h("div", { cls: "ads-page" }, pending);
  if (!items.length) return h("div", { cls: "ads-page is-in" }, empty("library", "Nothing in the Library yet", "The Library holds one approved picture for every person, place and object, and a voice for every speaker. Shots are made from them, so they stay the same from clip to clip.", null));
  const kinds = ["place", "person", "object", "voice"].filter((k) => items.some((it) => it.kind === k));
  if (!kinds.includes(S.libKind)) S.libKind = "all";
  // Folders: the page shows one card for a base and the versions that follow it; opening the card shows them all.
  if (S.folder && !(p.library[S.folder] && (d.folders || {})[S.folder])) S.folder = null;
  const inFolder = S.folder ? members(d, S.folder).map((id) => p.library[id]) : null;
  const show = inFolder || items.filter((it) => (S.libKind === "all" || it.kind === S.libKind) && !(it.base && p.library[it.base]));
  const order = d.next.filter((e) => e.kind === "library").map((e) => e.id);
  const rank = (it) => Math.min(...members(d, it.id).map((id) => (order.indexOf(id) < 0 ? 1e6 : order.indexOf(id))));  // a folder sorts by its most urgent member
  if (!inFolder) show.sort((a, b) => rank(a) - rank(b));
  let dragged = null;
  const canTake = (it) => dragged && dragged !== it.id && p.library[dragged]?.kind === it.kind && baseOf(p, dragged) !== baseOf(p, it.id);
  return h("div", { cls: "ads-page" + (animate ? " is-in" : ""), vars: { "--card-w": CARD[S.card] + "px" } },
    pending,
    pagehead("Library", `${d.summary.library.done} of ${d.summary.library.of} approved${extraWord(d.summary.extra)}`, h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } },
      noteCount(d.word_notes) ? btn(`Words to look at (${noteCount(d.word_notes)})`, { quiet: true, title: "What to look at in the Library's descriptions before their pictures are made. Advice only.",
        onclick: () => openWordNotes(ctx, Object.keys(p.library)) }) : null,
      (d.voices || []).some((v) => !v.item) ? btn(`Add voice cards (${d.voices.filter((v) => !v.item).length})`, { icon: "voice", title: "A card for everyone who speaks: the words that describe the voice, the same in every clip",
        onclick: async () => { try { const r = await post("/ads/api/voices/ensure", { name: S.name }); S.libKind = "voice"; await reload(); toast(`${r.added.length} voice card${r.added.length === 1 ? "" : "s"} added`); } catch (e) { toast(e.message, "bad"); } } }) : null,
      btn(sizesLabel(d.sizes), { icon: "list", title: "How big each character and thing is, side by side to scale. The Studio writes the sizes into every still.", onclick: () => openSizes(ctx) }),
      jobButton("making", btn(makeAllLabel(d.making), { icon: "image", title: "Choose Library pictures for a batch, or check progress and stop an active batch.", onclick: () => makeAll(ctx) })),
      btn("Add to the Library", { icon: "plus", onclick: () => newItem(ctx) }))),
    inFolder ? h("div", { cls: "ads-crumbs", style: { margin: "0 0 16px" } }, btn("All of the Library", { quiet: true, icon: "grid", onclick: () => { S.folder = null; render(); } }), icon("folder", 16),
        h("span", { cls: "t-card" }, d.names[S.folder]), h("span", { cls: "t-meta" }, `the base and ${inFolder.length - 1} version${inFolder.length === 2 ? "" : "s"} that follow${inFolder.length === 2 ? "s" : ""} it`))
      : chips([["all", "All"], ...kinds.map((k) => [k, KIND_WORD[k]])], S.libKind, (v) => (S.libKind = v)),
    inFolder ? null : h("p", { cls: "t-meta", style: { margin: "0 0 16px" } }, "Drag one card onto another of the same kind to make a folder: the one you drop follows the one underneath."),
    h("div", { cls: "ads-grid" }, show.map((it, i) => {
      const all = inFolder ? [it.id] : members(d, it.id), folder = !inFolder && all.length > 1;
      const worst = ["needs_redoing", "missing", "draft", "approved"].find((s) => all.some((id) => d.states.library[id].state === s));  // a folder shows its most urgent state
      const st = folder ? worst : d.states.library[it.id].state;
      const label = folder ? `${d.names[it.id]}, a folder of ${all.length}, ${STATE_WORD[st]}` : `${d.names[it.id]}, ${STATE_WORD[st]}`;
      const card = h("button", { cls: "ads-card" + (animate && i < 12 ? " is-in" : "") + (folder ? " is-folder" : ""), type: "button", vars: { "--i": i }, "aria-current": String(S.sel?.kind === "item" && all.includes(S.sel.id)),
        "aria-label": label, draggable: it.kind === "voice" ? null : "true",
        onclick: () => { if (folder) { S.folder = it.id; S.sel = { kind: "item", id: it.id }; S.insp = true; render(); } else select("item", it.id); },
        ondragstart: (e) => { dragged = it.id; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", it.id); },
        ondragend: () => { dragged = null; S.root.querySelectorAll(".ads-card.is-drop").forEach((x) => x.classList.remove("is-drop")); },
        ondragover: (e) => { if (canTake(it)) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; card.classList.add("is-drop"); } },
        ondragleave: () => card.classList.remove("is-drop"),
        ondrop: (e) => { card.classList.remove("is-drop"); if (!canTake(it)) return; e.preventDefault(); const id = dragged; dragged = null; joinFolder(ctx, id, it.id); } },
        picture(approvedFile(it) || newestFile(it), d.names[it.id], KIND_ICON[it.kind], it.kind === "voice" ? (it.description || "No description yet") : "No picture yet", S.fresh?.item === it.id),
        folder ? h("span", { cls: "count", title: `A folder: ${all.map((id) => d.names[id]).join(", ")}` }, icon("folder", 12), String(all.length)) : null,
        inFolder && i === 0 ? h("span", { cls: "count" }, "Base") : null,
        h("span", { cls: "id" }, h("span", { cls: "ellipsis" }, it.id)), h("span", { cls: "name" }, d.names[it.id]), pill(all.some(running) ? "running" : st));
      return card;
    }), inFolder ? h("button", { cls: "ads-card ads-addcard", type: "button", "aria-label": `Add a version of ${d.names[S.folder]}`, onclick: () => addVersion(ctx, S.folder) },
      h("span", { cls: "pic" }, h("span", { cls: "hint" }, icon("plus", 24), `Add a version of ${p.library[S.folder].name}`))) : null));
}

function sheetView() {
  const sw = (n, v) => h("div", { cls: "ads-swatch", style: { background: `var(${v})` } }, h("span", { cls: "t-meta", style: { color: /accent/.test(v) ? "var(--accent-ink)" : /ok|warn|bad|stale/.test(v) ? "var(--bg)" : null } }, n));
  return h("div", { cls: "ads-page is-in ads-sheet" }, pagehead("Component sheet", "Every size, colour and control the app is built from", btn("Back", { onclick: () => { S.page = null; render(); } })),
    h("div", {}, h("p", { cls: "t-meta" }, "Type"), h("p", { cls: "t-hero" }, "Start your first film"), h("p", { cls: "t-title" }, "Board"), h("p", { cls: "t-section" }, "Scene 11"),
      h("p", { cls: "t-card" }, "Kesari in the rain"), h("p", { cls: "t-body" }, "Rain streams down his face; he squints into the dark and keeps going."), h("p", { cls: "t-meta" }, "C01 · 12 s · label text"), h("p", { cls: "t-meta dimmer" }, "Help text, the dimmest")),
    h("div", {}, h("p", { cls: "t-meta" }, "Surfaces and colours"), h("div", { cls: "rowx", style: { marginTop: "8px" } }, sw("bg", "--bg"), sw("surface 1", "--s1"), sw("surface 2", "--s2"), sw("surface 3", "--s3"), sw("accent", "--accent"), sw("ok", "--ok"), sw("warn", "--warn"), sw("bad", "--bad"), sw("stale", "--stale"))),
    h("div", {}, h("p", { cls: "t-meta" }, "Buttons"), h("div", { cls: "rowx", style: { marginTop: "8px" } }, btn("Make this picture", { main: true }), btn("Plain"), btn("Quiet", { quiet: true }), btn("With icon", { icon: "plus" }), btn("", { icon: "more", title: "Icon only" }),
      btn("Disabled", { main: true, disabled: true }), h("span", { cls: "ads-why" }, "The reason sits beside a disabled button."))),
    h("div", {}, h("p", { cls: "t-meta" }, "States"), h("div", { cls: "rowx", style: { marginTop: "8px" } }, Object.keys(STATE_WORD).map((s) => pill(s)))),
    h("div", {}, h("p", { cls: "t-meta" }, "Field"), h("div", { style: { maxWidth: "320px", marginTop: "8px" } }, field("Name", h("input", { placeholder: "hanuman ep02", "aria-label": "Example field" }), "Help text under a field"))),
    h("div", {}, h("p", { cls: "t-meta" }, "Cards"), h("div", { cls: "ads-grid", style: { marginTop: "8px" } }, ["missing", "draft", "approved", "needs_redoing"].map((s, i) => h("button", { cls: "ads-card is-in", type: "button", vars: { "--i": i }, "aria-label": `Example card, ${STATE_WORD[s]}` },
      h("span", { cls: "pic" }, h("span", { cls: "hint" }, icon("image", 24), "No still yet")), h("span", { cls: "id" }, h("span", {}, "C0" + (i + 1)), h("span", {}, "12 s")), h("span", { cls: "name" }, "The tiny figure in the heaving forest"), pill(s))))),
    rainStates());
}

// ---------------------------------------------------------------- inspector
function inspectorBody() {
  const d = S.data, p = d.project, sel = S.sel;
  const sec = (title, ...kids) => h("section", { cls: "ads-sec" }, title ? h("p", { cls: "t-meta" }, title) : null, kids);
  const reasons = (list, ic) => h("ul", { cls: "ads-list" }, list.map((r) => h("li", {}, icon(ic, 16), h("span", {}, r[0].toUpperCase() + r.slice(1)))));
  if (!sel) return [sec(null, guide(S.tab))];
  if (sel.kind === "item" && p.library[sel.id]) return itemInspector(ctx, p.library[sel.id]);
  if (sel.kind === "shot" && p.shots[sel.id]) {
    const sh = p.shots[sel.id];
    return shotInspector(ctx, sh, [
      // advice (level info, such as how a sacred figure is framed) is marked with a dot; a warning with the alert sign
      // a craft note (plan section 25, step 4) has Not for this shot: it is not said for this shot again, and no prompt changes
      (d.warnings || []).some((w) => w.shot === sh.id) ? sec("To look at", h("ul", { cls: "ads-list" }, d.warnings.filter((w) => w.shot === sh.id).map((w) =>
        h("li", {}, icon(w.level === "info" ? "dot" : "alert", 16), h("span", {}, w.text[0].toUpperCase() + w.text.slice(1),
          w.craft ? h("span", { style: { display: "block", marginTop: "4px" } }, btn(NOT_FOR, { quiet: true, title: notForTitle(w.rule),
            onclick: () => post("/ads/api/shot/quiet", { name: S.name, id: sh.id, rules: [w.rule] }).then(reload, (e) => toast(e.message, "bad")) })) : null))))) : null,
      // why the shot is in the film (plan section 25, step 7b): the owner's reason, changed in Edit the shot, never in a prompt
      purposeLine(sh) ? sec(WHY_LABEL.purpose, h("p", { cls: "t-body", "data-part": "shot-why" }, sh.purpose)) : null,
      (sh.cuts || []).length ? sec("Cuts in this shot", h("div", { style: { display: "grid", gap: "12px" } },
        sh.opens ? h("div", {}, h("p", { cls: "t-meta" }, "As the shot opens"), h("p", { cls: "t-body" }, sh.opens)) : null, sh.cuts.map((c) => h("div", {},
        h("p", { cls: "t-meta t-mono" }, `${Number(c.start).toFixed(1)} s · ${String(c.framing || "").replace(/\s+/g, " ")}`), h("p", { cls: "t-body" }, c.action || ""), c.camera ? h("p", { cls: "t-meta dimmer" }, "Camera: " + c.camera) : null)))) : null,
      sec("Goes in", sh.uses.length ? sh.uses.map((u, n) => { const it = p.library[u.item], f = it ? approvedFile(it) : null;
        return h("div", { cls: "ads-slot" }, h("span", { cls: "pic" }, f ? h("img", { src: media(f, 96), alt: "", loading: "lazy" }) : icon(KIND_ICON[u.role] || "image", 16)),
          h("div", { style: { minWidth: 0 } }, h("p", { cls: "t-body ellipsis" }, `${n + 1} · ${d.names[u.item] || u.item}`), h("p", { cls: "t-meta" }, it && d.states.library[u.item].state !== "approved" ? "No approved picture yet" : `The ${u.role}${laterWord(sh, p, u.item)}`)));
      }) : h("p", { cls: "t-body dim" }, "No pictures are attached to this shot.")),
      sec("Join to the clip before", joinControl(ctx, sh)),
      sh.lines?.length ? sec("Spoken in this shot", sh.lines.map((l) => h("p", { cls: "t-body", style: { marginBottom: "6px" } }, h("span", { cls: "t-meta" }, l.speaker + (l.off_screen ? ", from off screen" : "") + (l.delivery ? `, ${l.delivery}` : "") + ": "), `“${l.text}”`))) : null,
      sh.narration?.length || sh.sound ? sec("Sound", sh.narration?.length ? h("p", { cls: "t-body" }, sh.narration.join(" ")) : null, sh.sound ? h("p", { cls: "t-meta", style: { marginTop: "6px" } }, sh.sound) : null) : null]);
  }
  return [sec(null, h("p", { cls: "t-body dim" }, "That item is no longer in this project."))];
}
// With nothing selected, the inspector says what this step is and how it goes, in three moves.
const GUIDE = {
  story: ["The film on paper", ["Write or paste the script on the left.", "Press Plan shots: by rules, which is free, or with the AI chosen in Settings.",
    "Open Look and places to set the film's look and the words for each place."], "Select a shot in the list to see what goes into it."],
  library: ["Everyone and everything, once", ["Each person, place and thing gets one picture you approve.", "Select a card, press Make this picture, and look at the draft.",
    "Approve it. Every still and clip is then made from it."], "Make all makes every picture that is ready, one after another."],
  board: ["The film, shot by shot", ["Select a shot.", "Make its still, the first frame, and approve it.", "Make its clip, and keep the take you like."],
    "The Next button at the top always goes to the next thing that is ready."],
};
function guide(tab) {
  const g = GUIDE[tab], i = TABS.findIndex((t) => t[0] === tab);
  if (!g) return h("p", { cls: "t-body dim" }, "Select something to see what goes into it and what it needs.");
  return h("div", { cls: "ads-guide" }, h("p", { cls: "eyebrow" }, `Step ${i + 1} of ${TABS.length}: ${TABS[i][1]}`), h("p", { cls: "t-card" }, g[0]),
    h("ol", {}, g[1].map((x) => h("li", {}, x))), h("p", { cls: "tip t-meta" }, g[2]));
}

// The inspector is drawn again whenever what it shows changes. While the same thing stays selected you keep your place:
// how far you had scrolled, the control you were in, and what you had typed there. A new selection starts at the top.
function renderInspector(animate) {
  const main = S.root.querySelector(".ads-main");
  const old = main.querySelector(".ads-inspector");
  const was = old ? { key: S.inspKey, place: notePlace(old, [""]) } : null;
  old?.remove();
  S.inspKey = null;
  if (S.view !== "app" || !S.insp || S.page || ["cut","animcode"].includes(S.tab) || reviewing()) return;
  const narrow = window.innerWidth < 1100;  // on a narrow window it only appears for a selection, over the work area
  if (narrow && !S.sel) return;
  const aside = h("aside", { cls: "ads-inspector ads-scroll" + (animate ? " is-in" : ""), "aria-label": "Inspector" },
    h("div", { cls: "ads-inspector-close" }, btn("", { quiet: true, icon: "x", title: "Hide the inspector ( [ )", onclick: () => { if (narrow) S.sel = null; else S.insp = false; render(); } })),
    inspectorBody());
  main.append(aside);
  S.inspKey = `${S.name}|${S.tab}|${S.sel ? S.sel.kind + ":" + S.sel.id : ""}`;
  if (was && was.key === S.inspKey) restorePlace(was.place, aside, [""]);
}

function runList() {
  const d = S.data, ready = d.next.filter((e) => e.ready && (e.action === "make" || e.action === "redo" || e.action === "sheet"));  // a sheet: it opens the person or thing, where the sheet is made
  const act = active(), done = S.runs.filter((r) => r.status === "done" || r.status === "failed" || r.status === "cancelled").slice(-8).reverse();
  const title = (t) => h("p", { cls: "t-meta", style: { padding: "12px 16px 4px" } }, t);
  const nameOf = (r) => runLabel(r);
  const left = budgetLines(d.budget);  // what is left to make and the time it adds up to (ads/budget.py); nothing when the server sent none
  const took = (r) => (r.seconds ? (r.seconds < 90 ? `${r.seconds} s` : `${Math.round(r.seconds / 60)} min`) : "");
  const openRun = (r) => { S.drawer = false; const k = r.target?.kind; if (k === "rain") { if (r.result) shotUi.take = r.result.n; return goTo({ kind: "clip", id: r.target.id }); }
    if (k === "still" || k === "clip") return goTo({ kind: k, id: r.target.id });
    if (k === "layout") { shotUi.openLayout = { shot: r.target.id, n: r.result ? r.result.n : null }; return goTo({ kind: "still", id: r.target.id }); }  // a layout is shown on its shot's still card
    if (k === "views") { if (r.result) libraryState.ver = r.result.n; return goTo({ kind: "library", id: (r.result && r.result.item) || r.target.id }); }  // Views of this place: the first new view
    if (r.result) libraryState.ver = r.result.n; goTo({ kind: "library", id: r.target.id }); };
  return h("aside", { cls: "ads-drawer", "aria-label": "Run list" },
    h("header", {}, h("div", { cls: "grow" }, h("h2", { cls: "t-card" }, "Run list"), h("p", { cls: "t-meta" }, act.length ? `${act.length} running. One confirm starts one run.` : ready.length ? `${ready.length} ready to make. One confirm starts one run.` : "Nothing is ready to make")),
      btn("", { quiet: true, icon: "x", title: "Close the run list", onclick: () => { S.drawer = false; render(); } })),
    h("div", { cls: "ads-scroll" },
      going(d.clip_queue) ? btn("View clip queue", { onclick: ctx.openQueue }) : null,
      left.length ? h("div", { cls: "ads-budget", role: "group", "aria-label": "What is left to make" }, h("p", { cls: "t-meta" }, "Left to make, going by what has finished on this computer"),
        left.map((l) => h("p", { cls: "t-body", "data-warn": l.warn ? "1" : null }, l.text))) : null,
      act.length ? [title("Running now"), act.map((r) => h("button", { cls: "ads-row", type: "button", onclick: () => openRun(r) }, icon("play"), h("span", { cls: "ellipsis" }, `Making: ${runLabel(r)}`),
        h("span", { cls: "t-meta t-mono" }, S.held.includes(r.id) ? "saving" : S.live[r.id] != null ? S.live[r.id] + "%" : "working")))] : null,
      ready.length ? [title("Ready to make"), ready.map((e) => h("button", { cls: "ads-row", type: "button", onclick: () => { S.drawer = false; goTo(e); } },
        icon(e.kind === "clip" ? "play" : "image"), h("span", { cls: "ellipsis" }, e.label),
        ((t) => h("span", { cls: "t-meta", title: e.optional ? "No shot uses this picture yet, so the film does not wait for it" : t ? t.title : null }, e.optional ? "extra" : t ? t.text : "open"))(rowTime(d.budget, e))))] : null,
      done.length ? [title("Finished"), done.map((r) => h("button", { cls: "ads-row", type: "button", title: r.status === "failed" && r.error ? r.error : null, onclick: () => openRun(r) }, icon(r.status === "done" ? "check" : "alert"),
        h("span", { cls: "ellipsis" }, r.status === "done" ? (r.result ? (r.target?.kind === "views" ? `${nameOf(r)}: ${viewsWord(r.result.count || 1)}` : `${nameOf(r)}: ${r.target?.kind === "rain" ? "take" : "version"} ${r.result.n}`) : `${nameOf(r)}: ${r.note || "nothing new"}`) : `${nameOf(r)}: failed, not retried`),
        h("span", { cls: "t-meta t-mono" }, took(r))))] : null,
      !act.length && !ready.length && !done.length ? h("p", { cls: "t-body dim", style: { padding: "16px" } }, "When a picture, still or clip has everything it needs, it appears here with the minutes it should take.") : null));
}

// ---------------------------------------------------------------- runs: watch, show, collect
const bareTitle = () => document.title.replace(/^\d+% · /, "");
function paintRun() {
  const el = S.root?.querySelector(".ads-run");
  if (!el) return;
  const a = active()[0], txt = el.querySelector(".txt"), bar = el.querySelector(".bar"), dot = el.querySelector(".dot");
  if (silent(S.fails)) {  // the reads are failing: say so, and do not go on showing a per cent that is no longer known
    txt.textContent = "Not answering"; bar.hidden = true; dot.hidden = false; el.title = "The Studio's server is not answering. Open the run list (Q)"; document.title = bareTitle(); return;
  }
  if (!a) {
    const d = S.data, job = d ? jobChip(d.directing, d.making) : "";  // no engine run is out, but a line or a job may be working
    if (going(d?.clip_queue)) {
      txt.textContent = "Clip queue running"; bar.hidden = true; dot.hidden = false;
      el.title = "Open the run list for the clip queue"; return;
    }
    txt.textContent = job || "Nothing running"; bar.hidden = true; dot.hidden = false;
    el.title = !job ? "Open the run list (Q)" : going(d.directing) ? `${job}: paid requests are going out, one at a time. Press Direct every shot on the Story tab to see them or to stop.`
      : `${job}: the next picture is being started. Press Make all in the Library to see the line or to stop it.`;
    document.title = bareTitle(); return;
  }
  const pct = S.live[a.id], secs = Math.max(0, Math.round((Date.now() - new Date(a.at).getTime()) / 1000));
  txt.textContent = `${runLabel(a)} · ${pct != null ? pct + "%" : "working"} · ${secs} s`;
  bar.hidden = false; dot.hidden = true; bar.firstChild.style.transform = `scaleX(${pct != null ? pct / 100 : 0.08})`;
  el.title = `Making: ${runLabel(a)}. Open the run list (Q)`;
  document.title = (pct != null ? pct + "% · " : "") + bareTitle();
}

// ---- a line (Make all) and a job (Direct every shot) work on the server, whether or not their dialog is open.
// The page shows where each stands in the header and on its own button, and tells an open dialog. These only read.
const going = (job) => !!job && job.status === "running";
const jobButton = (kind, b) => { b.setAttribute("data-job", kind); return b; };
function paintJobs() {
  paintRun();
  const d = S.data;
  if (!d || !S.root) return;
  const set = (kind, text) => S.root.querySelectorAll(`[data-job="${kind}"] .ellipsis`).forEach((x) => { if (x.textContent !== text) x.textContent = text; });
  set("directing", directLabel(d.directing)); set("making", makeAllLabel(d.making));
}
function tellJobs() {
  const d = S.data;
  if (!d) return;
  for (const kind of ["directing", "making"]) for (const fn of [...S.listeners[kind]]) { try { fn(d[kind]); } catch { /* a dialog that is gone */ } }
}
// A dialog asks to be told where a job stands; the answer is a function that ends it.
function onJob(kind, fn) { S.listeners[kind].add(fn); return () => S.listeners[kind].delete(fn); }
// A dialog that started, stopped or found a job hands its state over, so the header and the watcher know at once.
function job(kind, value) {
  if (!S.data) return;
  S.data[kind] = value;
  S.root.querySelector(".cc-home")?.updateDirection?.();
  paintJobs(); tellJobs();
  if (going(value)) watchRuns();
}
// A line or a job that ended while its dialog was closed says how it ended, in a note that stays: the header and the
// button look the same after a failure as after a good end, and for the paid job a failure has cost money. An open
// dialog (it is still listening) shows the end itself. The note only tells: nothing is started or tried again.
const JOBS = ["directing", "making"];
function ended(kind, value) {
  if (!value || going(value) || S.listeners[kind].size) return;
  toast(kind === "directing" ? directWord(value) : lineWord(value), value.status === "failed" ? "bad" : "info",
    ["Look", () => (kind === "directing" ? directAll(ctx) : makeAll(ctx))]);
}
// A project that is left (the Projects page, the Studio closed, another project opened) is not watched any more, so
// no read would ever see its line or job go from working to ended. What was working is written down when it is left,
// and its end is said, once, when the project is opened again.
function leaving() { if (S.data && S.name) S.left[S.name] = JOBS.filter((kind) => going(S.data[kind])); }
function cameBack(name) {
  const was = S.left[name] || [];
  delete S.left[name];
  if (!was.length) return;
  tellJobs();  // a dialog that went with the page it was on stops listening here
  for (const kind of was) ended(kind, S.data[kind]);
}
// Where Make all's line stands, read cheaply: the status-only route when this server has it, else the project itself.
let lineRoute = null;
async function readLine(name) {
  const q = "?name=" + encodeURIComponent(name);
  if (lineRoute !== false) {
    try { const j = await get("/ads/api/library/make_all_status" + q); lineRoute = true; return j.line; }
    catch (e) { if (lineRoute || !e.bare || (e.status !== 404 && e.status !== 405)) throw e; lineRoute = false; }
  }
  return (await get("/ads/api/project" + q)).making;
}
// -> true when the job or the line ended and the page was read again
async function readJobs(name) {
  const d = S.data, was = { directing: going(d.directing), making: going(d.making) };
  if (going(d.production)) {
    const {job} = await get("/ads/api/production/status?poll=1&name="+encodeURIComponent(name));
    if (S.name !== name || S.data !== d) return false;
    if(going(job)){
      d.production=job;
      S.root.querySelector(".cc-home")?.updateJob?.(job);
    }
    if (!going(job)) {
      await reload();
      if (S.name === name && job) toast(job.message || "Production "+job.status, job.status==="failed"?"bad":"info",
        ["View production",()=>{S.page="director"; S.directorTab=job.mode==="film"?"Command Center":"Production"; render();}]);
      return true;
    }
  }
  if (going(d.clip_queue)) {
    const { queue } = await get("/ads/api/clips/status?name=" + encodeURIComponent(name));
    if (S.name !== name || S.data !== d) return false;
    d.clip_queue = queue;
    if (!going(queue)) {
      await reload();
      if (S.name === name) toast(queue?.error || ("Clip queue " + (queue?.status || "ended")), queue?.error ? "bad" : "info", ["View queue", ctx.openQueue]);
      return true;
    }
  }
  if (was.directing) d.directing = (await get("/ads/api/direct/status?name=" + encodeURIComponent(name))).job;
  if (was.making) d.making = await readLine(name);
  if (S.name !== name || S.data !== d) return false;
  paintJobs(); tellJobs();
  if (!((was.directing && !going(d.directing)) || (was.making && !going(d.making)))) return false;
  for (const kind of JOBS) if (was[kind]) ended(kind, d[kind]);
  await reload();  // it ended: the prompts or the pictures on the page are old now
  return true;
}

// One look at the server. It reads what is out and collects what has finished; it never starts or retries a run.
async function syncRuns() {
  if (S.view !== "app") return stopWatching();
  if (S.paused || S.syncing) return;
  const visit = S.visit;
  S.syncing = true;
  try { await look(S.name, visit); }
  catch (e) { if (visit === S.visit && S.view === "app") unanswered(e); return; }
  finally { if (visit === S.visit) S.syncing = false; }
  if (visit !== S.visit) return;
  // `asked` still set: a press started a run while this look was out, so the list read here may not hold it yet
  if (S.view === "app" && S.data && !S.asked && !going(S.data.production) && !going(S.data.clip_queue) && !keepWatching(S.runs, S.data.making, S.data.directing, awaited())) stopWatching();
}
// A paid plan is being written and this page is not the one that asked for it (the page was opened again meanwhile):
// the page looks now and then, so the plan is offered when it arrives. The page that asked hears from its own request.
const awaited = () => !!(S.data && S.data.planning && !S.planOut);
async function look(name, visit) {
  const left = () => S.visit !== visit || S.name !== name || S.view !== "app";
  let news = null, heard = false, read = false;
  // The run list is read when a run is known to be out, and once whenever a press on this page has just started one
  // (`asked`): the page learns of its own new run from this read. Without it the run would never be watched.
  if (S.asked || active().length || going(S.data.production) || going(S.data.clip_queue) || going(S.data.making) || !S.known || S.fails) {
    const asked = S.asked;
    const j = await post("/ads/api/runs/sync", { name });
    if (left()) return;
    if (asked) S.asked = false;
    // by id, not by what this request collected: Make all's line, or another tab, may have collected the run first
    news = runChanges(S.known ? S.runs : null, j.runs);
    S.runs = j.runs; S.live = j.live || {}; S.held = j.held || []; S.known = true; heard = true;
    const sig = runSignature(S.runs, S.live);
    if (sig !== S.runSig) { S.runSig = sig; S.changedAt = Date.now(); }  // a per cent or a state changed: read quickly again for a while (poll_logic)
    paintRun();
  }
  if (!(news && news.changed) && (going(S.data.production) || going(S.data.clip_queue) || going(S.data.directing) || going(S.data.making))) {
    S.jobTick += 1;
    if (S.jobTick % 2 === 0) { read = await readJobs(name); if (left()) return; heard = true; }
  }
  if (!(news && news.changed) && !read && awaited()) {
    S.planTick += 1;
    if (S.planTick % 4 === 0) {  // every five seconds or so: a read of the project, nothing else
      const request = ++reads;
      const data = await get("/ads/api/project?name=" + encodeURIComponent(name));
      if (left()) return;
      heard = true;
      if (!data.planning) {  // it ended while nobody was waiting for the answer: say where the plan is, once
        if (!show(data, request)) return;
        read = true;
        toast(arrivedWord(data.plan_waiting), data.plan_waiting ? "info" : "bad", data.plan_waiting ? ["Look at the plan", () => { setTab("story"); openHeld(ctx); }] : null);
      }
    }
  }
  if (!heard) return;
  const back = answered();  // true when the server answers again after a silence: everything is read again
  if (back) paintRun();
  if (!(news && news.changed) && !(back && !read)) return;
  const arrived = news ? news.arrived.map(arrivalOf) : [];
  for(const a of arrived)if(a.kind==="still"&&S.page==="studio"&&S.desk?.id===a.shot&&S.desk.tab!=="edit"&&!S.desk.playing){
    S.desk.version=a.n;S.desk.compare=null;
  }
  if (arrived.length) S.fresh = arrived[arrived.length - 1];
  await reload();
  if (left()) return;
  for (const r of news ? news.failed : []) toast(failedWord(runLabel(r), r), "bad");  // the reason as the server gives it; the run is not started again
  for (const a of arrived) {
    if (a.kind === "still") toast(`The still for ${a.shot} is ready`, "info", ["Look", () => { shotUi.still = a.n; goTo({ kind: "still", id: a.shot }); }]);
    else if (a.kind === "clip") toast(`A new take of ${a.shot} is ready`, "info", ["Review", () => { shotUi.take = a.n; review(a.shot); }]);
    else if (a.kind === "layout") toast(`A layout for ${a.shot} arrived (draft)`, "info", ["Look", () => { shotUi.openLayout = { shot: a.shot, n: a.n }; goTo({ kind: "still", id: a.shot }); }]);
    else if (a.views) toast(`Views of ${S.data.names[a.place] || a.place} arrived: ${viewsWord(a.views)}`, "info", ["Review", () => { libraryState.ver = a.n; goTo({ kind: "library", id: a.item }); }]);
    else toast(`A new picture of ${S.data.names[a.item] || a.item} is ready`, "info", ["Review", () => { libraryState.ver = a.n; goTo({ kind: "library", id: a.item }); }]);
  }
  if (arrived.length) setTimeout(() => { S.fresh = null; }, 1500);
}
// The reads that fail in a row are counted. After three the header says so and one note explains; nothing is lost.
function unanswered(e) {
  const was = silent(S.fails);
  S.fails = tally(S.fails, false);
  if (was || !silent(S.fails)) return;
  paintRun();
  S.silentNote = toast(e && !e.offline ? `The run list could not be read: ${String(e.message || e).replace(/[.\s]+$/, "")}. Runs are not lost: this page catches up when it can be read again.` : SILENT_WORD, "bad");
}
function answered() {
  const was = silent(S.fails);
  S.fails = tally(S.fails, true);
  if (was) { S.silentNote?.remove(); S.silentNote = null; }
  return was;  // true when the server is back after a silence: the page then reads everything again
}
// Called after every press that starts a run, and when a project is opened with something still working.
// The next read waits pollEvery(): 1.2 s for the first seconds of a run and just after a change, 4 s otherwise. One read
// is out at a time: S.timer is the waiting timer, or true while a read is out (it is null once the watcher stopped).
function watchRuns() {
  const now = Date.now();
  S.asked = true;
  if (!S.timer) S.watchFrom = now;
  S.changedAt = now;  // a press started a run: news is expected soon
  if (S.timer !== true) { clearTimeout(S.timer); nextLook(); }
  syncRuns();
}
function nextLook() { const now = Date.now(); S.timer = setTimeout(lookAgain, pollEvery(now - (S.watchFrom || 0), now - (S.changedAt || 0))); }
async function lookAgain() {
  const visit = S.visit;
  S.timer = true;
  try { await syncRuns(); } finally { if (S.visit === visit && S.timer === true) nextLook(); }
}
function stopWatching() { clearTimeout(S.timer); S.timer = null; paintRun(); }
// Job status can change without advancing the manifest revision.
let reads = 0, lastShown = 0;
async function reload() {
  if (S.view !== "app") return;
  const request = ++reads;
  const {name, visit} = S;
  const left = () => S.visit !== visit || S.view !== "app" || S.name !== name;
  let data;
  try { data = await get("/ads/api/project?name=" + encodeURIComponent(name)); }
  catch (e) { if (!left() && request > lastShown) toast(e.message, "bad"); return; }
  if (!left()) show(data, request);
}
// The project as it was just read, put on the page: the header, the rail, the work area and the inspector.
function show(data, request) {
  const current = S.data?.project;
  if (current && current.created === data.project.created) {
    if (current.rev > data.project.rev || (current.rev === data.project.rev && request < lastShown)) return false;
  } else if (request < lastShown) return false;
  lastShown = Math.max(lastShown, request);
  // a line or a job that was working on the page as it stood: its end can arrive here, with any read of the project
  const was = S.data ? JOBS.filter((kind) => going(S.data[kind])) : [];
  S.data = data;
  if (S.planOut) S.data.planning = true;  // this page's own request for a plan is still out
  const hd = S.root.querySelector(".ads-header");
  hd.replaceWith(header()); paintRail(); paintRun();
  renderWork(false); renderInspector(false);
  if (S.drawer) { S.root.querySelector(".ads-drawer")?.remove(); S.root.querySelector(".ads-main").append(runList()); }
  tellJobs();
  for (const kind of was) ended(kind, data[kind]);
  if (!S.timer && (going(data.production) || going(data.clip_queue) || keepWatching(S.runs, data.making, data.directing, awaited()))) watchRuns();
  return true;
}
// Plan with AI tells the page when its paid request goes out and when it is back. While it is out the Story page says
// so and offers no second plan; when it is back the project is read again, so a plan that waits is offered there.
function planning(on) {
  S.planOut = !!on;
  if (S.view !== "app" || !S.data) return;
  if (on) { S.data.planning = true; if ((S.tab === "story" && !S.page)||S.root.querySelector(".cc-home")) renderWork(false); return; }
  return reload();
}
function review(shotId) { S.review = shotId; S.rkeys = null; if (shotId != null) { S.tab = "board"; S.page = null; } render(); }
const ctx = { S, get, post, media, toast, dialog, reload, referencePreview, render: () => render(), renderInspector: (a) => renderInspector(a), watchRuns, where, select: (k, id) => select(k, id),
  openReview:(id,n,idea)=>{
    if(idea)return openReviewedShot(ctx,id,idea,n);
    Object.assign(S.desk,{id,version:n,compare:null,playing:false});
    continuityReview(ctx,true);
  },
  review, renderWork: () => renderWork(false), reviewKeys: (m) => { S.rkeys = m; }, setTab: (id) => setTab(id), goTo: (e) => goTo(e),
  job: (kind, value) => job(kind, value), onJob: (kind, fn) => onJob(kind, fn), jobButton, planning: (on) => planning(on) };
Object.assign(ctx, { creativeEdit: (id, brief, opening) => editShot(ctx, S.data.project.shots[id],
  { tab:"clip", at:opening ? "creative-opening" : "direct-words", brief, opening }), prepareRetake: (id, plan) => prepareRetake(ctx, id, plan), openQueue: () => {
  closeLayers(); S.page = "director"; S.directorTab = "Render plan"; S.review = null; render();
  S.root.querySelector(".ads-work").scrollTop = 0;
}, go: (view) => go(view), openProject: (name) => openProject(name), pagehead: (t, sub, r) => pagehead(t, sub, r),
  openDelete: (kind, args, after) => openDelete(ctx, kind, args, after),
  openLook: () => { setTab("story"); openLook(ctx); } });  // Story > Look and places, from a drawer that points there (the film's look is chosen only there). Make a copy (film.js): back to the list, open the copy; the bin (bin.js): a delete dialog, a bin page

// ---------------------------------------------------------------- navigation and render
function goTo(e) {
  if (e.kind === "library") { S.tab = "library"; S.libKind = "all"; S.sel = { kind: "item", id: e.id }; }
  else { S.tab = "board"; S.filter = "all"; S.sel = { kind: "shot", id: e.id }; }
  S.page = null; S.insp = true; S.review = null; render();
  S.root.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "center" });
  // a sheet is made from its own card: it is opened, and only its press inside starts the run
  const it = e.kind === "library" && e.action === "sheet" ? S.data.project.library[e.id] : null;
  if (it) openSheet(ctx, it);
}
function goNext() { if (S.data?.first) goTo(S.data.first); }
function setTab(id) {
  if (S.view !== "app") return;
  S.tab = id; S.page = null; S.review = null; closeLayers();
  if (S.sel && ((id === "library") !== (S.sel.kind === "item"))) S.sel = null;  // a selection belongs to its own workspace
  render();
}
// A selection takes effect only once both reads belong to the latest navigation.
let navigation = 0;
async function go(view) {
  const request = ++navigation;
  closeLayers(); S.page = null;
  if (view === "projects") {
    leaving(); stopWatchingQuiet();
    S.root.querySelectorAll(".ads-toast[data-project]").forEach((x) => x.remove());
    S.view = "projects"; S.name = null; S.data = null; S.sel = null;
    try {
      const j = await get("/ads/api/projects");
      if (request !== navigation) return;
      S.projects = j.projects; S.studioBin = j.studio_bin || 0;
    } catch (e) {
      if (request !== navigation) return;
      S.projects = []; toast(e.message, "bad");
    }
  }
  render();
  return request;
}
async function openProject(name) {
  if (!S.root) return;
  const request = ++navigation;
  closeCardMenus();
  S.root.querySelectorAll(".ads-toast[data-studio-entry]").forEach((x) => x.remove());  // a whole film's Undo belongs to the Projects page
  let data, runs, runsError;
  try { data = await get("/ads/api/project?name=" + encodeURIComponent(name)); }
  catch (e) { if (request === navigation) toast(e.message, "bad"); return; }
  if (request !== navigation) return;
  try { runs = (await get("/ads/api/runs?name=" + encodeURIComponent(name))).runs; }
  catch (e) { runsError = e; }
  if (request !== navigation) return;
  leaving(); stopWatchingQuiet();
  S.data = data; S.name = name; S.view = "app"; S.sel = null;
  Object.assign(shotUi, { shot: null, still: null, take: null, makeClip: null, makeStill: null, openLayout: null });
  S.castId = null; S.filmCheck = null; S.assistant = null; S.creative = null; S.directorTab = "Command Center"; S.filter = S.libKind = "all"; S.folder = S.page = S.review = S.rkeys = null;
  S.tab = S.data.project.scenes.length ? "board" : "story"; S.seen = {};
  S.desk = {};
  if (S.desktop) S.page = "director";
  if (S.desktop) try { localStorage.setItem("ads.desktop.project", name); } catch {}
  S.visit = (S.visit || 0) + 1;
  S.runs = runs || []; S.known = !runsError;
  render();
  if (runsError) toast(runsError.message, "bad");
  cameBack(name);
  filmOpened(ctx);
  if (runsError || going(data.production) || going(data.clip_queue) || keepWatching(S.runs, data.making, data.directing, awaited())) watchRuns();
}
function workBody(animate) {
  if (S.page === "studio") return studioView(ctx);
  if (S.page === "director") return directorView(ctx);
  if (S.page === "sheet") return sheetView();
  if (S.page && S.page.nodeType) return S.page;
  if (S.view === "projects") return projectsView();
  if (reviewing()) return reviewView(ctx);
  return { story: (a) => storyView(ctx, a), library: libraryView, board: boardView, cut: () => cutView(ctx), animcode: () => animCodeView(ctx) }[S.tab](animate);
}
// The work area is drawn again in place. Unless the page is a new one (animate), you keep your place in it: the scroll,
// the control you were in (the script box, a level in the Cut) and what you had typed there.
function renderWork(animate) {
  const w = S.root.querySelector(".ads-work");
  if (S.view==="app" && !S.page && S.tab==="animcode" && w.firstElementChild?.classList.contains("ac-work") && S.workKey===workKey()) return;
  w.querySelector(".ac-work")?.dispose?.();
  const place = animate ? null : notePlace(w, [""]);
  w.replaceChildren(workBody(animate));
  if (place) restorePlace(place, w, [""]); else w.scrollTop = 0;
  // Written down here, where the page is drawn, and after it is drawn (a view can settle the folder or the review shot
  // itself): a folder opened by a read of the project, or another shot in review mode, is then the page render() knows.
  S.workKey = workKey();
}
// The whole page, drawn again. The header and the rail are new each time. The work area, the notes and any open
// dialog stay where they are, so a redraw never takes away a dialog or what is typed in it: a dialog closes by its
// own buttons, by Esc, or by going to another step.
// The work area starts at the top, with its entrance, only when it shows another page: another view, project, step,
// extra page, review shot or Library folder. Closing a dialog, the menu or the run list, or changing the lights,
// leaves the page as it is: its scroll, the control in focus and what is typed.
const workKey = () => [S.view, S.name || "", S.tab, S.page ? (S.page.nodeType ? "report" : S.page) : "", reviewing() ? "review:" + S.review : "", S.folder || ""].join("|");
function render() {
  const first = !S.seen[S.view + S.tab + (S.page ? "p" : "")];
  S.seen[S.view + S.tab + (S.page ? "p" : "")] = true;
  const main = S.root.querySelector(".ads-main");
  S.root.querySelector(".ads-header").replaceWith(header());
  const oldRail = S.root.querySelector(".ads-rail"), nowRail = rail();
  if (oldRail && nowRail) oldRail.replaceWith(nowRail); else if (oldRail) oldRail.remove(); else if (nowRail) main.before(nowRail);
  main.querySelectorAll(":scope > .ads-drawer, :scope > .ads-menu, :scope > .ds-shade").forEach((x) => x.remove());
  if (S.shown !== S.view) main.querySelectorAll(":scope > .ads-dialog-bg").forEach((x) => x.remove());  // a dialog belongs to the view it was opened in
  S.shown = S.view;
  renderWork(workKey() !== S.workKey);
  renderInspector(first);
  if (S.drawer && S.view === "app") main.append(runList());
  if (S.menu) {
    const panel=menu();
    main.append(h("div",{cls:"ds-shade",onclick:()=>{S.menu=false;render();}}),panel);
    panel.querySelector("button")?.focus({preventScroll:true});
  }
  if (S.page!=="studio") S.root.style.removeProperty?.("--art");
  if (S.view === "app") keepPrompter(ctx); else closePrompter(true);  // an open Prompter stays open when the page redraws
  document.title = S.view === "app" ? `${S.data.project.title || S.name} · AI Director Studio` : "AI Director Studio";
  paintRun();
}

function showKeys() {
  const rows = [["1 2 3 4 5", "Story, Library, Board, Cut, AnimCode"], ["N", "Go to the next thing to do"], ["Q", "Open or close the run list"], ["Space", "In the Cut: play or pause the film (left and right arrows step one frame)"], ["R", "On the Board: review takes large (K keep, X reject, arrows move)"], ["[", "Show or hide the inspector"], ["Esc", "Close what is open"], ["?", "This list"]];
  const d = dialog("Keys", h("div", { cls: "ads-kv" }, rows.map(([k, v]) => [h("span", { cls: "t-mono" }, k), h("span", {}, v)])), [btn("Close", { onclick: () => d.remove() })]);
}
async function checkInterface() {
  S.menu = false; render();
  const results = await tour(api);
  S.page = h("div", { cls: "ads-page is-in" }, pagehead("Interface check", `${results.filter((r) => r.ok).length} of ${results.length} checks pass at ${window.innerWidth} px wide`, btn("Back", { onclick: () => { S.page = null; render(); } })),
    h("div", { cls: "ads-report" }, results.map((r) => h("div", { cls: "line", "data-ok": String(r.ok) }, icon(r.ok ? "check" : "x"), h("div", {}, h("p", { cls: "t-body" }, r.name), r.detail ? h("p", { cls: "t-meta" }, r.detail) : null)))));
  render();
  return results;
}
// Every key pressed while the Studio is open comes through here first (the window, on the way down).
// Two jobs: keep the key from the page underneath, and do what the key means in the Studio (keys_logic.js).
// Inside ComfyUI the page underneath has its own shortcuts on the window (Ctrl+Enter queues its graph, R, N, Ctrl+S):
// a key pressed outside the Studio's own box (the body, the button that opened it) is stopped here; a key pressed
// inside it is stopped where it leaves the box (see open()). The Studio covers the whole page, so nothing is lost.
function onKey(e) {
  if (!S.root || !S.root.isConnected) return;
  if (S.root.querySelector(".theme-dialog")) return;
  const t = e.target, inside = !!(t && t.nodeType && S.root.contains(t));
  if (stopsAtTheDoor(true, inside)) e.stopPropagation();
  const tag = t && t.tagName ? t.tagName : "";
  if (S.view==="app" && (e.ctrlKey || e.metaKey) && e.key.toLowerCase()==="k" && !S.root.querySelector(".ads-dialog-bg")) {
    e.preventDefault(); findShot(ctx); return;
  }
  if (S.page==="studio" && !S.menu && !S.drawer && !S.root.querySelector(".ads-dialog-bg") &&
      !/^(INPUT|TEXTAREA|SELECT)$/.test(tag) && !e.ctrlKey && !e.altKey && !e.metaKey) {
    if (t?.getAttribute?.("role")==="slider") return;
    if (e.key===" " && tag!=="BUTTON" && tag!=="SUMMARY" && !e.repeat && S.root.querySelector(".ds-play")) {
      e.preventDefault(); S.root.querySelector(".ds-play").click(); return;
    }
    if (e.key==="Escape" && (S.desk?.zoom || S.desk?.compare)) {
      e.preventDefault(); if(S.desk.zoom) S.desk.zoom=false; else S.desk.compare=null;
      renderWork(); return;
    }
    if(e.key==="Escape" && S.design==="gallery" && S.desk?.viewer) {
      e.preventDefault();S.desk.viewer=false;S.desk.playing=false;S.desk.tab="direction";renderWork();return;
    }
  }
  if (S.page==="studio" && !S.menu && !S.drawer && !S.root.querySelector(".ads-dialog-bg") &&
      !/^(INPUT|TEXTAREA|SELECT)$/.test(tag) && !e.ctrlKey && !e.altKey && !e.metaKey &&
      ["ArrowLeft","ArrowRight"].includes(e.key)) {
    e.preventDefault(); stepFrame(ctx, e.key==="ArrowLeft" ? -1 : 1); return;
  }
  const act = keyAction({ key: e.key, ctrl: e.ctrlKey, meta: e.metaKey, alt: e.altKey, typing: /^(INPUT|TEXTAREA|SELECT)$/.test(tag) || !!(t && t.isContentEditable), onButton: tag === "BUTTON",
      inSheet: !!(t && t.closest && t.closest(".scoresheet")) },
    { view: S.view, tab: S.tab, page: !!S.page, menu: S.menu, drawer: S.drawer, dialog: !!S.root.querySelector(".ads-dialog-bg"), dialogs: S.root.querySelectorAll(".ads-dialog-bg").length, prompter: !!prompterState.open, reviewing: reviewing(),
      reviewKeys: Object.keys(S.rkeys || {}), cutKeys: Object.keys(cutState.keys || {}) });
  if (!act) return;
  e.preventDefault();
  ({ closeLayers: () => { const focus=S.menu;closeLayers(); render();if(focus) S.root.querySelector('.ads-header [title="Menu"]')?.focus(); },
    closeTop: () => { const all = S.root.querySelectorAll(".ads-dialog-bg"); all[all.length - 1]?.remove(); },
    closePrompter: () => closePrompter(),
    leaveReview: () => review(null),
    reviewKey: () => S.rkeys[act.key](),
    cutKey: () => cutState.keys[act.key](),
    review: () => review(reviewing() ? null : (S.sel?.kind === "shot" ? S.sel.id : "")),
    tab: () => setTab(TABS[act.n - 1][0]),
    next: () => goNext(),
    runs: () => { S.drawer = !S.drawer; S.menu = false; render(); },
    inspector: () => { S.insp = !S.insp; render(); },
    keys: () => showKeys() })[act.do]();
}
const stopKey = (e) => e.stopPropagation();
const KEY_EVENTS = ["keydown", "keyup", "keypress"];
// Paste, copy and cut are not key events: the browser sends them to the control in focus, and from there they travel
// up to the document, where the page underneath listens (ComfyUI pastes a picture or a workflow into its graph, and
// copies its selected nodes over the clipboard). Inside the Studio they go no further than the Studio; outside it
// (the page body, where the focus falls after a press) they are stopped where they enter. Only the travelling is
// stopped, never the event itself: a field still takes a paste, and selected text is still copied.
const CLIP_EVENTS = ["paste", "copy", "cut"];
const stopOutside = (e) => { if (S.root && S.root.isConnected && !(e.target && e.target.nodeType && S.root.contains(e.target))) e.stopPropagation(); };

let wasNarrow = null;
function onResize() {
  const narrow = window.innerWidth < 1100;
  if (narrow !== wasNarrow && S.root) { wasNarrow = narrow; renderInspector(false); }
}

function stopWatchingQuiet() { clearTimeout(S.timer); S.timer = null; S.runSig = null; S.asked = false; S.runs = []; S.live = {}; S.held = []; S.planOut = false; S.known = false; S.fails = 0; S.syncing = false; S.silentNote?.remove(); S.silentNote = null; }
function close() {
  ++navigation;
  S.root?.querySelector(".ac-work")?.dispose?.();
  stopWatchingQuiet();
  window.removeEventListener("keydown", onKey, true);
  window.removeEventListener("resize", onResize);
  if (S.root) [...KEY_EVENTS, ...CLIP_EVENTS].forEach((type) => S.root.removeEventListener(type, stopKey));
  CLIP_EVENTS.forEach((type) => window.removeEventListener(type, stopOutside, true));
  S.root?.remove(); S.root = null; S.workKey = null;
  S.view = S.name = S.data = S.sel = null;
  S.onclose?.();
}

// what the checks and the ComfyUI button use
export const api = { S, go, openProject, setTab, render, close, review: (id) => review(id), runChecks: () => runChecks(S.root), checkInterface,
  openBin: () => (S.view === "app" ? openBin(ctx) : openStudioBin(ctx)),  // the tour looks at a bin page: it only reads
  select: (kind, id) => select(kind, id), toggle: (what, on) => { S[what] = on; render(); },
  showKeys: () => showKeys(), closeLayers: () => { closeLayers(); render(); }, closePrompter: () => closePrompter(), renderInspector: () => renderInspector(false),
  pause: (on) => { S.paused = !!on; }, sync: () => syncRuns(), toast: (text, kind, action) => toast(text, kind, action), ctx,
  // What is open in the inspector: the shot or item, the version looked at, the make panels with what is typed in them.
  // With no argument it is read; with one it is put back. Check the interface holds it for the length of its walk.
  panels: (put) => {
    const only = (from, keys) => Object.fromEntries(keys.map((k) => [k, from[k]]));
    if (!put) return { shot: only(shotUi, ["shot", "still", "take", "makeStill", "makeClip"]), item: only(libraryState, ["item", "ver", "make"]) };
    Object.assign(shotUi, put.shot); Object.assign(libraryState, put.item);
  } };

export async function open(opts = {}) {
  if (S.root) return api;
  if (!document.querySelector("link[data-ads]")) document.head.append(h("link", { rel: "stylesheet", href: new URL("./ads.css", import.meta.url).href, "data-ads": "" }));
  if (!document.querySelector("link[data-ads-workspace]")) document.head.append(h("link", { rel: "stylesheet", href: new URL("./workspace.css", import.meta.url).href, "data-ads-workspace": "" }));
  if (!document.querySelector("link[data-studio]")) document.head.append(h("link", {rel:"stylesheet",href:new URL("./studio.css", import.meta.url).href,"data-studio":""}));
  if (!document.querySelector("link[data-designs]")) document.head.append(h("link", {rel:"stylesheet",href:new URL("./themes.css", import.meta.url).href,"data-designs":""}));
  if (!document.querySelector("link[data-command]")) document.head.append(h("link", {rel:"stylesheet",href:new URL("./command_center.css", import.meta.url).href,"data-command":""}));
  if (!document.querySelector("link[data-animcode]")) document.head.append(h("link", {rel:"stylesheet",href:new URL("./animcode.css", import.meta.url).href,"data-animcode":""}));
  S.desktop = !!opts.desktop;
  S.embedded = !!opts.embedded; S.onclose = opts.onclose || null;
  S.root = h("div", { cls: "ads", lang: "en" });
  applyDesign(S,savedDesign());
  try { if(localStorage.getItem("ads.reduce")==="true") S.root.setAttribute("data-reduce-motion",""); } catch {}
  (opts.mount || document.body).append(S.root);
  // a key pressed inside the Studio goes no further than the Studio: the page underneath never sees it
  KEY_EVENTS.forEach((type) => S.root.addEventListener(type, stopKey));
  CLIP_EVENTS.forEach((type) => { S.root.addEventListener(type, stopKey); window.addEventListener(type, stopOutside, true); });
  // the button that opened the Studio keeps the focus otherwise, and a key pressed there belongs to the page underneath
  const held = document.activeElement;
  if (held && held !== document.body && !S.root.contains(held) && typeof held.blur === "function") held.blur();
  window.addEventListener("keydown", onKey, true);
  window.addEventListener("resize", onResize);
  S.root.append(h("header", { cls: "ads-header" }), h("div", { cls: "ads-main" }, h("main", { cls: "ads-work ads-scroll" }), h("div", { cls: "ads-toasts", "aria-live": "polite" })));
  if (await go("projects") !== navigation) return api;
  let project = opts.project;
  if (!project && S.desktop) {
    const saved = localStorage.getItem("ads.desktop.project");
    project = S.projects.find(x => x.name === saved && !x.error)?.name || S.projects.find(x => !x.error)?.name;
  }
  if (project) await openProject(project);
  window.__ads = api;
  return api;
}
