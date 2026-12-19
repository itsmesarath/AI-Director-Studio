import { h, btn, seconds, pill, icon } from "./ui.js";
import { budgetLines, rowTime, minutesWord } from "./budget_logic.js";
import { soundStudio } from "./soundstudio.js";
import { productionView } from "./production.js";
import { clipQueue } from "./clipqueue.js";
import { retakesView } from "./retakes.js";
import { creativeView } from "./creative.js";
import { assistantView, priorities, priorityKey } from "./assistant.js";
import { previzView } from "./previz.js";
import { postProduction } from "./postproduction.js";
import { qualityView } from "./quality.js";
import { repairView } from "./repair.js";
import { frameMatch } from "./frame_match.js";
import { continuityView } from "./continuity.js";
import { castView } from "./cast.js";
import { filmCheck } from "./filmcheck.js";
import { makeAll } from "./auto.js";
import { compareTakes } from "./compare.js";
import { commandCenter } from "./command_center.js";

const row = (...kids) => h("div", { cls: "dir-row" }, kids);
const meta = (text) => h("p", { cls: "t-meta" }, text);
const label = (text) => h("h2", { cls: "t-section" }, text);
const link = (text, onclick, disabled = false) => btn(text, { quiet: true, onclick, disabled });

const action = shot => shot.action || shot.title || shot.opens || (shot.cuts || []).map(c => c.action).filter(Boolean).join(" ") || "No action specified";

function frame(ctx, shot, end = false, width = 320) {
  const versions = shot.still?.versions || [];
  const pic = versions.find(v => v.n === shot.still.approved) || versions.at(-1);
  const clip = shot.takes.find(t => t.n === shot.kept);
  const props = { cls: "dir-frame", "aria-label": shot.id };
  if (clip?.file && /\.(mp4|mov|webm|m4v)$/i.test(clip.file))
    return h("video", { ...props, src: ctx.media(clip.file), preload: "metadata", playsinline: true, muted: true,
      onloadedmetadata: e => {
        const v = e.currentTarget, span = ctx.S.data?.spans?.[shot.id];
        const at = end ? (span?.out_f ?? clip.frames ?? v.duration * 24) - 1 : (span?.in_f ?? 0);
        v.currentTime = Math.max(.001, Math.min(v.duration - .001, (at + .5) / 24));
      } });
  if (pic?.file) return h("img", { ...props, src: ctx.media(pic.file, width), alt: shot.id, loading: "lazy" });
  const refs = ctx.referencePreview?.(shot, shot.cuts?.[0]?.size);
  return h("div", props, refs || shot.cuts?.[0]?.size || shot.id);
}

function continuity(ctx, before, now) {
  const { names, warnings, project } = ctx.S.data;
  const panel = (shot) => {
    const scene = project.scenes.find(sc => sc.id === shot.scene);
    return h("section", {}, frame(ctx, shot, shot === before), label(shot.id), meta(ctx.where(scene)),
      h("p", {}, shot.opens || action(shot)),
      shot.uses.map(u => meta([names[u.item] || u.item, shot.sides?.[u.item], shot.looks?.[u.item], u.job].filter(Boolean).join(" · "))));
  };
  const notes = [];
  for (const field of ["sides", "looks", "facing"]) {
    for (const [id, value] of Object.entries(now[field] || {})) {
      const was = before[field]?.[id];
      if (was && value && was !== value) notes.push((names[id] || id) + " · " + field + " · " + was + " → " + value);
    }
  }
  if (before.scene !== now.scene) notes.push("Scene changes from " + before.scene + " to " + now.scene + ".");
  for (const w of warnings || []) if (w.shot === now.id) notes.push(w.text);
  const body = h("div", { cls: "dir-stack" }, h("div", { cls: "dir-pair" }, panel(before), panel(now)),
    label("Continuity notes"), meta("Based on the shot plan and Studio checks. Review the pictures for visual changes."),
    notes.length ? notes.map(n => h("p", {}, n)) : meta("No changes flagged in the recorded directions."));
  const bg = ctx.dialog("Continuity · " + before.id + " → " + now.id, body, [
    link("Close", () => bg.remove()), btn("Open " + now.id, { main: true, onclick: () => { bg.remove(); ctx.goTo({ id: now.id, kind: "clip" }); } })]);
  bg.firstChild.classList.add("dir-wide");
}

function schedule(ctx) {
  const { S } = ctx, d = S.data;
  S.root.querySelectorAll(".ads-toast[data-stage]").forEach(t => t.remove());
  const jobs = d.next.filter(e => ["make", "redo", "sheet"].includes(e.action));
  const key = e => e.kind + ":" + e.id;
  const storage = priorityKey(S), order = priorities(S);
  const rank = e => order.includes(key(e)) ? order.indexOf(key(e)) : Infinity;
  const pending = jobs.filter(e => e.ready && !S.runs.some(r => ["queued","running"].includes(r.status) && r.target?.id === e.id));
  pending.sort((a,b) => rank(a) - rank(b));
  const selected = pending.filter(e => order.includes(key(e)));
  const times = selected.map(e => d.budget?.rows?.[key(e)]);
  const total = times.length && times.every(Number.isFinite) ? minutesWord(times.reduce((a,b) => a+b, 0)) : "";
  function save(list) {
    try { localStorage.setItem(storage, JSON.stringify(list)); ctx.renderWork(); }
    catch { ctx.toast("Priority order could not be saved in this browser.", "bad"); }
  }
  return h("section", { cls: "dir-stack" },
    clipQueue(ctx),
    row(label("Library and shot priorities"),
      btn(d.making?.status === "running" ? "Batch progress" : "Library batch", { icon: "image", onclick: () => makeAll(ctx,
        selected.filter(e => e.kind === "library").map(e => e.action === "sheet" ? "sheet:" + e.id : e.id)) }), meta(selected.length + " prioritized" + (total ? " · " + total : "")),
      selected.length ? btn("Open next", { main: true, onclick: () => ctx.goTo(selected[0]) }) : null,
      order.length ? link("Clear priorities", () => save([])) : null),
    meta("Priorities are saved in this browser. Library batch groups pictures. Add clips individually from their run cards."),
    budgetLines(d.budget).map(l => meta(l.text)),
    pending.length ? pending.map(e => {
      const id = key(e), i = order.indexOf(id), rest = order.filter(k => k !== id), t = rowTime(d.budget, e);
      return h("div", { cls: "dir-job" }, btn(i < 0 ? "Prioritize" : "Remove", { onclick: () => save(i < 0 ? [...rest,id] : rest) }),
        h("strong", {}, e.label), h("span", { title: t?.title }, t?.text || "No estimate"),
        i >= 0 && e !== selected[0] ? link("First", () => save([id,...rest])) : null,
        link("Open", () => ctx.goTo(e)));
    }) : meta("No new renders are ready to start."),
    jobs.filter(e => !e.ready).map(e => row(link(e.label, () => ctx.goTo(e)), meta(e.blocked_by?.join(" · ") || "Waiting for prerequisites"))));
}

export function directorView(ctx) {
  const { S } = ctx, d = S.data, p = d.project;
  const order = p.scenes.flatMap(sc => sc.shots), shots = order.map(id => p.shots[id]);
  const prior = new Map(order.map((id,i) => [id, shots[i-1]]));
  const duration = shots.reduce((n,s) => n + Number(s.length_s), 0);
  const library = { ...d.summary.library, of: d.summary.library.of + (d.summary.sheets?.left || 0) };
  const tab = S.directorTab || "Command Center";
  function switchTab(t) {
    const center=t==="Command Center"||S.directorTab==="Command Center";
    S.directorTab = t;
    if(center)ctx.render();else ctx.renderWork();
    S.root.querySelector(".ads-work").scrollTop = 0;
  }
  const review = d.next.filter(e => e.action === "choose" || e.action === "review");
  const warnings = d.warnings || [];
  const groups=[
    ["Develop", "Assistant", "Creative Director", "Cast"],
    ["Stage", "Storyboard", "Previsualization", "Continuity"],
    ["Produce", "Production", "Render plan", "Review"],
    ["Refine", "Match frames", "Repair", "Retakes"],
    ["Finish", "Sound Studio", "Film QC", "Post-production"]
  ];
  const tools=()=>h("nav", { cls: "dir-tabs", "aria-label":"Director sections" },
    groups.map(([group, ...items],i) => h("div", { cls: "dir-group" }, h("span", {}, icon(["pen","layers","mark","sliders","film"][i],16),group),
      items.map(t => h("button", { type: "button", "aria-pressed": String(tab === t), onclick: () => switchTab(t) },
        t + (t === "Review" ? " · " + (review.length + warnings.length) : ""))))));
  if(tab==="Command Center")return commandCenter(ctx,switchTab,tools);
  const progress = (name, value, target) => h("button", { cls: "dir-progress", type: "button", onclick: () => ctx.setTab(target) },
    row(h("strong", {}, name), h("span", { cls: "t-mono" }, value.of ? value.done + " / " + value.of : "Not required")),
    h("progress", { value: value.done, max: value.of || 1, "aria-label": name }));
  const open = id => ctx.goTo({ kind: "clip", id });
  async function edit(id, change) {
    const name = S.name;
    try {
      await ctx.post("/ads/api/shot/storyboard", { name, id, rev: p.rev, ...change });
      if (S.name === name) { await ctx.reload(); ctx.toast(id + " updated"); }
    } catch (e) {
      if (S.name !== name) return;
      ctx.toast(e.message, "bad");
      await ctx.reload();
    }
  }
  // A proportional strip of the actual edit, with kept shots in gold.
  function timeline() {
    if (!shots.length) return null;
    return h("div", { cls:"dir-strip", role:"group", "aria-label":"Shot timeline" },
      shots.map((sh,i) => h("button", {type:"button", "data-kept":String(sh.kept != null),
        style:{flexGrow:String(Number(sh.length_s)||1),"animationDelay":Math.min(i,10)*30+"ms"},
        title:sh.id + " · " + seconds(sh.length_s) + (sh.kept ? " · Kept" : ""),
        "aria-label":"Open " + sh.id + " on Board", onclick:()=>open(sh.id) })));
  }
  const gallery = S.storyboardLayout !== "list";
  const layout = (value,text) => btn(text,{ quiet:(value==="gallery") !== gallery, icon:value==="gallery"?"grid":"list",
    onclick:()=>{ S.storyboardLayout=value; ctx.renderWork(); } });
  function card(sc, id, i) {
    const sh = p.shots[id], prev = prior.get(id);
    const stage = d.states.stills[id].state === "approved" ? "clips" : "stills";
    const timing = h("input", { type: "number", min: 3, max: 15, step: 0.5, value: sh.length_s, "aria-label": id + " planned seconds" });
    const save = btn("Set", { disabled: true, onclick: () => {
      if (timing.reportValidity() && timing.value) edit(id, { length_s: timing.valueAsNumber });
    } });
    timing.oninput = () => { save.disabled = !timing.value || timing.valueAsNumber === sh.length_s; };
    const controls = h("div", { cls: "dir-controls" }, row(timing, meta("sec"), save),
      row(link("Earlier", () => edit(id, { step: -1 }), !i), link("Later", () => edit(id, { step: 1 }), i === sc.shots.length - 1)));
    return h("article", { cls: "dir-card" },
      h("button", { cls: "dir-pic", type: "button", title: "Open " + id, onclick: () => open(id) }, frame(ctx, sh),
        gallery ? h("span",{cls:"dir-time"},seconds(sh.length_s)) : null),
      h("div", { cls: "dir-info" }, row(h("strong", { cls: "t-mono" }, id), meta(sh.kept != null ? "Take " + sh.kept : stage === "clips" ? "Clip" : "Still"), pill(d.states[stage][id].state)),
        h("p", {cls:"dir-action",title:action(sh)}, action(sh)),
        row(link("Open", () => open(id)), prev ? link("Continuity", () => continuity(ctx, prev, sh)) : null,
          sh.takes.length ? link("Review", () => ctx.review(id)) : null,
          sh.takes.length > 1 ? link("Compare", () => compareTakes(ctx, sh)) : null)),
      gallery ? h("details", {cls:"dir-timing"},h("summary",{},"Timing and order"),controls) : controls);
  }
  const entering = S.root.querySelector(".dir-page")?.getAttribute("data-section") !== tab;
  return h("div", { cls: "ads-page dir-page" + (entering ? " is-entering" : ""), "data-section":tab },
    ctx.pagehead("Director", [p.title || S.name, order.length + (order.length === 1 ? " shot" : " shots"), seconds(duration) + " planned"].join(" · "),
      row(btn("Command Center",{icon:"grid",onclick:()=>switchTab("Command Center")}),
        shots.some(s => s.kept || s.still?.approved) ? btn("Preview film", { icon: "play", onclick: () => { S.previewFilm = S.name; ctx.setTab("cut"); } }) : null,
        ["Assistant","Creative Director"].includes(tab) ? null : d.first ? btn("Resume", { main: true, onclick: () => ctx.goTo(d.first) }) : btn(order.length ? "Open cut" : "Write story", { main: true, onclick: () => ctx.setTab(order.length ? "cut" : "story") }))),
    timeline(),
    h("div", { cls: "dir-stats" }, progress("Library", library, "library"), progress("Stills", d.summary.stills, "board"), progress("Clips", d.summary.clips, "board")),
    tools(),
    tab === "Previsualization" ? previzView(ctx,switchTab) : tab === "Post-production" ? postProduction(ctx,switchTab) : tab === "Film QC" ? qualityView(ctx,switchTab) : tab === "Repair" ? repairView(ctx,switchTab) : tab === "Match frames" ? frameMatch(ctx,shots) : tab === "Continuity" ? continuityView(ctx,shots) : tab === "Sound Studio" ? soundStudio(ctx,shots) : tab === "Production" ? productionView(ctx) : tab === "Retakes" ? retakesView(ctx,shots,frame) : tab === "Creative Director" ? creativeView(ctx) : tab === "Assistant" ? assistantView(ctx,switchTab,continuity) : tab === "Cast" ? castView(ctx, shots, frame) : tab === "Render plan" ? schedule(ctx) : tab === "Review" ? h("section", { cls: "dir-stack" },
      filmCheck(ctx, shots, continuity),
      label("Decisions and notes"), !review.length && !warnings.length ? meta("No pending choices or notes.") : null,
      review.map(e => row(btn(e.label, { onclick: () => ctx.goTo(e) }))),
      warnings.map(w => row(w.shot ? btn(w.shot, { onclick: () => open(w.shot) }) : null, meta(w.text)))) :
    !shots.length ? meta("Plan shots in Story to start your storyboard.") :
    [h("div",{cls:"dir-row dir-layout"},meta("Open a frame to work on its shot. Adjust trims in Cut."),
      row(layout("gallery","Gallery"),layout("list","List"))),
      p.scenes.map(sc => h("section", { cls: "dir-scene" }, label("Scene " + sc.id + " · " + ctx.where(sc)),
        h("div",{cls:gallery ? "dir-gallery" : "dir-list", "data-aspect":p.aspect},
          sc.shots.map((id,i) => card(sc,id,i)))))]);
}
