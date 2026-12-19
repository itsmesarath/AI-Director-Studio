import { h, btn } from "./ui.js";
import { rowTime } from "./budget_logic.js";
import { castEvidence, castMarkKey } from "./cast.js";

export const priorityKey = S => JSON.stringify(["ads.priority", S.name, S.data.project.created]);
export function priorities(S) {
  try {
    const list = JSON.parse(localStorage.getItem(priorityKey(S)));
    if (Array.isArray(list)) return list;
  } catch {}
  return [];
}

const decision = e => ["choose","review"].includes(e.action);
const count = (n, word) => n + " " + word + (n === 1 ? "" : "s");

// Use the server's readiness and required/optional distinctions. A shared
// reference can affect many shots without being their only prerequisite.
export function assistantPlan(d, runs = [], film, marked = () => false, seen = new Set(), order = []) {
  const p = d.project, shots = p.scenes.flatMap(sc => sc.shots.map(id => p.shots[id]));
  const required = d.next.filter(e => !e.optional);
  const optional = d.next.length - required.length;
  const choices = [], checks = [], ready = [], waiting = [], active = [], notes = [];
  const users = new Map(), pendingWords = new Set(d.words_waiting || []);
  const scan = film?.rev === p.rev ? film : null;
  const checked = new Set();
  for (const sh of shots) {
    for (const id of new Set(sh.uses.map(u => u.item))) {
      if (!users.has(id)) users.set(id, []);
      users.get(id).push(sh.id);
      const person = p.library[id];
      if (person?.kind !== "person") continue;
      const evidence = castEvidence(sh,id,person,p.library);
      const flag = marked(castMarkKey(p,id,{ sh, ...evidence }));
      if (flag || evidence.changed) checks.push({
        title: sh.id + " · " + (d.names?.[id] || id),
        why: [flag && "Marked for review in Cast.",evidence.changed && evidence.text].filter(Boolean),
        cast:id, appearance:sh.id, button:"Compare in Cast"
      });
    }
    if (pendingWords.has(sh.id)) choices.push({ title:sh.id + " · Review proposed wording",
      why:["Open Edit the shot to decide whether to use the waiting draft before rendering."],
      entry:{ kind:"clip", id:sh.id }, button:"Open shot" });
  }
  for (const r of scan?.results || []) {
    checked.add(r.shot.id);
    if (!r.flags) continue;
    const warnings = r.check.lines.filter(l => l.level === "warn").map(l => l.text);
    checks.push({ title:r.shot.id + " · Take " + r.shot.kept + " needs review",
      why:[...(r.changes || []), ...(r.join?.warn ? [r.join.text] : []), ...warnings, ...(r.tips || [])],
      tab:"Review", focus:r.shot.id, button:"See film check" });
  }
  const previous = new Map(shots.map((sh,i) => [sh.id,shots[i-1]]));
  for (const w of d.warnings || []) {
    const entry = w.shot && p.shots[w.shot] ? {kind:"clip",id:w.shot} : null;
    const before = previous.get(w.shot);
    const join = before && before.scene === p.shots[w.shot].scene ? [before,p.shots[w.shot]] : null;
    (w.level === "warn" ? checks : notes).push({ join, title:(w.shot || "Story") + " · Planning note",
      why:[w.text], entry, workspace:entry ? null : "story", button:entry ? "Open shot" : "Open Story" });
  }
  const busy = runs.filter(r => ["queued","running"].includes(r.status));
  const batch = [d.making,d.clip_queue,d.directing].some(job => job?.status === "running");
  const inFlight = batch || busy.length > 0;
  for (const e of required) {
    const item = e.kind === "library" && p.library[e.id];
    const id = item?.base && e.sheet ? item.base : e.id;
    const uses = item ? users.get(id) || [] : [];
    const why = [...(e.reasons || [])];
    const task = { entry:e, title:e.label, why, impact:uses.length,
      button:item ? "Open Library" : e.action === "review" ? "Review takes" : "Open shot" };
    if (uses.length) why.push("Used in " + count(uses.length,"shot") + " · " + uses.slice(0,5).join(", ") + (uses.length>5 ? " …" : ""));
    if (busy.some(r => r.target?.id === e.id &&
          (item || r.target.kind === e.kind || (e.kind === "clip" && r.target.kind === "rain"))) ||
        (e.kind === "clip" && d.clip_queue?.status === "running" &&
          d.clip_queue.items?.some(t => t.id === e.id && !["done","failed","skipped"].includes(t.state)))) {
      active.push(task);
    } else if (!e.ready) {
      why.push(...(e.blocked_by || []));
      waiting.push(task);
    } else if (decision(e) || item?.kind === "voice") {
      why.unshift(item?.kind === "voice" ? "Complete this voice description before making the clip." :
        "A draft is available. Review it before spending time on another render.");
      choices.push(task);
    } else {
      const time = rowTime(d.budget,e);
      task.time = time;
      const rank = order.indexOf(e.kind + ":" + e.id);
      task.rank = rank < 0 ? Infinity : rank;
      if (rank >= 0) why.unshift("Prioritized in Render plan.");
      if (e.action === "sheet") task.button = "Review sheet settings";
      if (item) why.push(...(d.word_notes?.[e.id] || []).map(n => n.text));
      if (!why.length) why.push("The project prerequisites are met. Check the inputs and settings before starting.");
      ready.push(task);
    }
  }
  const byUse = (a,b) => (b.impact || 0) - (a.impact || 0);
  choices.sort(byUse);
  ready.sort((a,b) => a.rank - b.rank || byUse(a,b));
  const remaining = shots.filter(s => s.kept != null && !checked.has(s.id)).length;
  const monitor = { title:"Production is in progress", why:["Check current work before starting another run."], tab:"Render plan", button:"View render plan" };
  const measure = { title:scan?.running ? "Film check in progress" : "Check the kept footage",
    why:[count(remaining,"kept clip") + " still to check for this project revision. This uses local video analysis."], tab:"Review", button:"Open film check" };
  const reviewed = [];
  for (let i=checks.length-1; i>=0; i--) {
    const task = checks[i];
    task.key = JSON.stringify([task.title,task.why]);
    if (seen.has(task.key)) reviewed.unshift(...checks.splice(i,1));
  }
  const next = !shots.length ? { title:"Plan your first shot", why:["Start with a scene and its cast."], workspace:"story", button:"Open Story" } :
    choices[0] || checks[0] || (inFlight && monitor) || (remaining && measure) || ready[0] || waiting[0] ||
    { title:"Review the final cut", why:["No required production tasks remain. Play the film and check transitions and sound before export."], workspace:"cut", button:"Open Cut" };
  return { next, choices, checks, reviewed, ready, waiting, active, notes, optional, remaining, inFlight };
}

export function assistantView(ctx, switchTab, continuity) {
  const { S } = ctx, d = S.data, p = d.project;
  const key = JSON.stringify([S.name,p.created,p.rev]);
  if (S.assistant?.key !== key) S.assistant = { key, seen:new Set() };
  const seen = S.assistant.seen;
  const plan = assistantPlan(d, S.runs, S.filmCheck, k => {
    try { return localStorage.getItem(k) === "1"; } catch { return false; }
  }, seen, priorities(S));
  const meta = text => h("p", { cls:"t-meta" }, text);
  const row = (...kids) => h("div", { cls:"dir-row" }, kids);
  function open(t) {
    if (t.entry) {
      if (t.entry.action === "review") return ctx.review(t.entry.id);
      if (t.entry.kind === "library") S.folder = null;
      return ctx.goTo(t.entry);
    }
    if (t.workspace) return ctx.setTab(t.workspace);
    if (t.cast) S.castId = t.cast;
    if (t.focus && S.filmCheck) S.filmCheck.only = false;
    switchTab(t.cast ? "Cast" : t.tab);
    if (t.appearance) {
      const match = [...S.root.querySelectorAll("[data-appearance]")].find(el => el.dataset.appearance === t.appearance);
      match?.scrollIntoView({ block:"center" });
    }
    if (t.focus) {
      const match = [...S.root.querySelectorAll("[data-checked-shot]")].find(el => el.dataset.checkedShot === t.focus);
      match?.scrollIntoView({ block:"center" });
    }
  }
  function card(t, primary = false) {
    const done = seen.has(t.key);
    const acknowledge = () => {
      if (done) seen.delete(t.key); else seen.add(t.key);
      ctx.renderWork();
    };
    return h("article", { cls: primary ? "dir-stack dir-check dir-advice" : "dir-result" },
      primary ? h("h2", { cls:"t-section" }, "Recommended next") : null,
      h("strong", {}, t.title), t.why.map(meta),
      row(btn(t.button, { main:primary, onclick: () => open(t) }),
        t.join ? btn("Compare with " + t.join[0].id, { quiet:true, onclick: () => continuity(ctx,...t.join) }) : null,
        t.key ? btn(done ? "Reopen note" : "Mark reviewed", { quiet:true, onclick:acknowledge }) : null,
        "time" in t ? h("span", { cls:"t-meta", title:t.time?.title }, t.time?.text || "No render estimate yet") : null));
  }
  function group(label, list, expanded = false) {
    if (!list.length || (list.length === 1 && list[0] === plan.next)) return null;
    const rows = list.filter(t => t !== plan.next);
    return h("details", { cls:"dir-result", open:expanded && rows.length>0 },
      h("summary", {}, label + " · " + list.length),
      list.includes(plan.next) ? meta("The first item is shown above.") : null,
      rows.map(t => card(t)));
  }
  return h("section", { cls:"dir-stack", "aria-label":"Director Assistant" },
    row(h("h2", { cls:"t-section" }, "Director Assistant"),
      btn("Refresh", { quiet:true, onclick: () => ctx.reload() }),
      btn("View priorities", { quiet:true, onclick: () => switchTab("Render plan") })),
    meta("Local project checks put decisions and warnings before new renders. Ready work follows your saved priorities, then shot count. Opening a recommendation starts no render."),
    card(plan.next,true),
    row(meta(plan.choices.length + " decisions · " + plan.checks.length + " to check · " +
      plan.ready.length + " ready · " + plan.waiting.length + " blocked"),
      plan.remaining ? btn("Film check · " + plan.remaining + " left", { quiet:true, onclick: () => switchTab("Review") }) : null),
    plan.inFlight ? meta("Production in progress. Check the run list before starting more work.") : null,
    group("Decisions",plan.choices,true), group("Check before rendering",plan.checks,true),
    group("Ready to prepare",plan.ready), group("Waiting for prerequisites",plan.waiting),
    group("Work in progress",plan.active), group("Other planning notes",plan.notes),
    group("Reviewed",plan.reviewed),
    plan.checks.length || plan.reviewed.length ? meta("Reviewed notes stay here for this project revision until reload. Cast marks and project data are unchanged.") : null,
    plan.optional ? meta(count(plan.optional,"optional Library task") + " excluded from recommendations.") : null);
}
