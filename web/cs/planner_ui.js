// Plan scene dialog. v7: "Plan with director" (local AI or rules, self-checked; Keep / Edit / Other idea cards),
// from one sentence or a pasted script. "Plan the shots" stays the plain rule planner. Rules first (free, instant). The local AI wording pass runs only on its own click,
// only when ComfyUI's queue is empty, and only changes words you accept.
import { iconEl } from "./icons.js";
import { fnInfo, fmtLen } from "./board.js";
import { shotChips } from "./outline.js";
import { phName, refState } from "./outline_logic.js";
import * as DL from "./director_logic.js";

export const EXAMPLE_IDEA = "A boy finds an old temple in the forest";

function wordDiff(h, a, b) {
  const A = String(a || "").split(/(\s+)/), B = String(b || "").split(/(\s+)/);
  const n = A.length, m = B.length;
  if (n * m > 40000) return h("span", {}, h("del", {}, a), " ", h("ins", {}, b));
  const L = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = []; let i = 0, j = 0;
  while (i < n && j < m) {
    if (A[i] === B[j]) { out.push(A[i]); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) out.push(h("del", {}, A[i++]));
    else out.push(h("ins", {}, B[j++]));
  }
  while (i < n) out.push(h("del", {}, A[i++]));
  while (j < m) out.push(h("ins", {}, B[j++]));
  return h("span", { cls: "csx-diff" }, out);
}

export function openPlanner(ctx, opts = {}) {
  const { h, S, vocab } = ctx;
  const p = S.p;
  const st = { plan: null, improved: null, accept: {} };
  const idea = h("textarea", { rows: 2, placeholder: "Who does what, where. For example: " + EXAMPLE_IDEA, "aria-label": "Scene in one sentence" });
  idea.value = opts.idea || "";
  const who = h("input", { placeholder: "Taken from the sentence" }), what = h("input", { placeholder: "Taken from the sentence" }), where = h("input", { placeholder: "Taken from the sentence" });
  const arc = h("select", { "aria-label": "Story shape" }, h("option", { value: "" }, "Pick from the sentence"), (vocab.templates || []).map((t) => h("option", { value: t.value }, `${t.label} (${t.slots} shots)`)));
  const count = h("input", { type: "number", min: 2, max: 12, placeholder: "Auto" });
  const target = h("input", { type: "number", min: 4, step: 1, value: opts.target_s || 42 });
  const PD = vocab.prompting || null; // look controls for every planned shot (atmosphere, backlight, depth of field)
  const atm = PD ? h("select", { "aria-label": "Something in the air" }, PD.atmospheres.map((o) => h("option", { value: o.value, title: o.hint }, o.label))) : null;
  const ap = PD ? h("select", { "aria-label": "Depth of field" }, PD.apertures.map((o) => h("option", { value: o.value, title: o.hint }, o.label))) : null;
  const back = PD ? h("input", { type: "checkbox", "aria-label": "Light from behind" }) : null;
  const lookOf = () => PD ? { atmosphere: atm.value, aperture: ap.value, backlight: back.checked } : undefined;
  const out = h("div", {});
  const status = h("div", { cls: "csx-dim", role: "status" }, "");
  const improveBtn = h("button", { disabled: true, title: "Rewords titles and actions with the local Ollama model. Sizes, moves and lengths stay as planned." }, iconEl("cpu"), "Improve wording (local AI)");
  const applyBtn = h("button", { cls: "csx-primary", disabled: true }, iconEl("plus"), "Add these shots");
  const planBtn = h("button", {}, iconEl("layout-grid"), "Plan the shots");
  const dirBtn = h("button", { cls: "csx-primary csx-dir-go" }, iconEl("wand"), "Plan with director");
  const useAI = h("input", { type: "checkbox", "aria-label": "Use the local AI", disabled: true });
  const aiNote = h("span", { cls: "csx-dim" }, "Checking the local AI...");
  const script = h("textarea", { rows: 7, "aria-label": "Script", placeholder: "Paste a script. Fountain works best: a scene heading (EXT. CAVE - DAWN), action lines, and a NAME line before each spoken line." });
  const sceneSel = h("select", { "aria-label": "Which script scene", hidden: true });
  st.src = "idea";
  const srcBtns = [["idea", "One sentence"], ["script", "From a script"]].map(([v, l]) => h("button", { cls: "csx-seg" + (v === "idea" ? " csx-on" : ""), "data-src": v, onclick: () => setSrc(v) }, l));
  const ideaBox = h("div", {}), scriptBox = h("div", { hidden: true });
  const setSrc = (v) => { st.src = v; srcBtns.forEach((b) => b.classList.toggle("csx-on", b.dataset.src === v)); ideaBox.hidden = v !== "idea"; scriptBox.hidden = v !== "script"; };
  ctx.GET("/cs/api/director/status").then((j) => {
    const on = !!(j && j.ok && j.local_ai && j.installed);
    useAI.disabled = !on; useAI.checked = on;
    aiNote.textContent = on ? `Local AI on: ${j.model}, free, on this computer. It waits whenever a video run needs the GPU.`
      : (j && j.local_ai ? `Ollama is open but ${j.model} is not installed. The director plans with its rules.` : "Local AI is off (open Ollama to use it). The director still plans with its rules and checks every shot.");
  }).catch(() => { aiNote.textContent = "Local AI status unknown. The director plans with its rules."; });
  const scenes = p.scenes || [];
  const nextScene = Math.max(0, ...(p.shots || []).map((s) => parseInt(s.scene) || 0), ...scenes.map((s) => parseInt(s.id) || 0)) + 1;
  const osc = opts.scene || null; // v3: planning one Outline scene (cast- and world-aware)
  const oscShots = osc ? (p.shots || []).filter((s) => String(s.scene) === String(osc.id)).length : 0;
  const mode = h("select", { "aria-label": "Where the shots go" },
    osc ? [oscShots ? h("option", { value: "replace:" + osc.id }, `Replace scene ${osc.id} (its ${oscShots} shots are archived, not deleted)`) : null,
      h("option", { value: "scene:" + osc.id }, oscShots ? `Add to scene ${osc.id}` : `Add to scene ${osc.id}`)]
      : [h("option", { value: "append" }, `Add as scene ${nextScene}`),
        [...new Set((p.shots || []).map((s) => String(s.scene ?? 1)))].map((sc) => h("option", { value: "replace:" + sc }, `Replace scene ${sc} (old shots are archived, not deleted)`))]);
  if (osc && osc.plan_with) arc.value = osc.plan_with;

  const runPlan = async () => {
    status.textContent = "Planning...";
    const j = await ctx.POST("/cs/api/plan_scene", { name: S.name, project: S.p, idea: idea.value, target_s: parseFloat(target.value) || 42,
      hero: who.value || undefined, object: what.value || undefined, place: where.value || undefined, arc: arc.value || undefined, count: parseInt(count.value) || undefined,
      scene_id: osc ? osc.id : undefined, look: lookOf() });
    if (!j.ok) { status.textContent = j.error || "Could not plan this sentence."; status.className = "csx-warn"; return; }
    status.className = "csx-dim";
    st.plan = j; st.improved = null; st.accept = {}; st.cards = null; improveBtn.hidden = false;
    if (mode.value === "append") j.scene.id = nextScene;
    if (osc) j.scene.id = osc.id;
    const castTxt = (j.scene_cast || []).map((c) => phName(c.name || c.ref)).join(", ");
    status.textContent = `${j.shots.length} shots, ${j.total_s} s, shape: ${j.template?.label || j.arc}.` +
      (j.world_aware ? ` Planned with Cast and World: ${castTxt || "nobody yet"}${j.location_ref ? " at " + ((p.world || []).find((w) => w.id === j.location_ref)?.name || phName(j.location_ref)) : ""}${j.axis ? ", line of action set" : ""}.` : "");
    draw();
  };
  planBtn.onclick = runPlan;
  const lookPinned = () => PD ? [atm.value !== "none" ? "atmosphere" : null, ap.value !== "auto" ? "aperture" : null, back.checked ? "backlight" : null].filter(Boolean) : [];
  const runDirector = async () => {
    if (st.src === "script" && !script.value.trim()) { status.textContent = "Paste a script first."; status.className = "csx-warn"; return; }
    status.className = "csx-dim";
    status.textContent = useAI.checked ? "The director is planning with the local AI on this computer. This takes about a minute; nothing is generated." : "The director is planning...";
    dirBtn.disabled = true; planBtn.disabled = true;
    const body = { name: S.name, project: S.p, idea: idea.value, target_s: parseFloat(target.value) || 42, hero: who.value || undefined, object: what.value || undefined,
      place: where.value || undefined, arc: arc.value || undefined, count: parseInt(count.value) || undefined, scene_id: osc ? osc.id : undefined,
      look: lookOf(), look_pinned: lookPinned(), use_ai: useAI.checked };
    if (st.src === "script") { body.script = script.value; body.script_scene = parseInt(sceneSel.value) || 0; delete body.idea; if (!target.dataset.touched) delete body.target_s; }
    let j;
    try { j = await ctx.POST("/cs/api/director/plan", body); } finally { dirBtn.disabled = false; planBtn.disabled = false; }
    if (!j.ok) { status.textContent = j.error || "The director could not plan this."; status.className = "csx-warn"; return; }
    st.plan = j; st.improved = null; st.accept = {}; st.cards = DL.initCards(j);
    if (mode.value === "append") j.scene.id = nextScene;
    if (osc) j.scene.id = osc.id;
    if (j.script_scenes) {
      sceneSel.innerHTML = ""; sceneSel.append(...j.script_scenes.map((x) => h("option", { value: x.index, selected: x.index === j.script_scene }, `${x.index + 1}. ${x.slug || x.title}${x.lines ? ` · ${x.lines} lines` : ""}`)));
      sceneSel.hidden = j.script_scenes.length < 2;
    }
    status.textContent = `${j.shots.length} shots, ${j.total_s} s. ${DL.sourceLine(j)}`;
    draw();
    requestAnimationFrame(() => status.scrollIntoView({ block: "start" }));
  };
  dirBtn.onclick = runDirector;
  target.addEventListener("input", () => { target.dataset.touched = "1"; });

  const shotsNow = () => {
    if (!st.plan) return [];
    if (st.cards) return DL.keptShots(st.cards);
    return st.plan.shots.map((s) => {
      const imp = st.improved && st.improved.find((x) => x.id === s.id);
      return imp && st.accept[s.id] ? { ...s, title: imp.title, action: imp.action, source: "ollama" } : s;
    });
  };

  const draw = () => {
    out.innerHTML = "";
    if (!st.plan) return;
    if (st.cards) return drawCards();
    const j = st.plan;
    const lab = (list, v) => (list || []).find((o) => o.value === v)?.label || v || "";
    const rows = j.shots.map((s) => {
      const f = fnInfo(vocab, s.function);
      const imp = st.improved && st.improved.find((x) => x.id === s.id);
      const differs = imp && (imp.title !== s.title || imp.action !== s.action);
      const lints = (j.lints || []).filter((i) => (i.shots || []).includes(s.id) && i.severity !== "info");
      return h("tr", {},
        h("td", {}, f ? h("span", { cls: "csx-badge", style: { background: f.colour }, title: f.question }, f.badge) : null, h("b", {}, s.id)),
        h("td", {}, f ? f.label : ""),
        h("td", {}, `${lab(vocab.sizes, s.size)} · ${lab(vocab.angles, s.angle)}`, h("div", { cls: "csx-dim" }, lab(vocab.moves, s.move)),
          s.look_summary ? h("div", { cls: "csx-chiprow csx-chiprow-tight" }, h("span", { cls: "csx-chip csx-look-chip", title: "Look: depth of field, air, light" }, s.look_summary)) : null,
          j.world_aware ? h("div", { cls: "csx-chiprow csx-chiprow-tight" }, shotChips(ctx, s, { side: true })) : null),
        h("td", { style: { textAlign: "right" } }, `${fmtLen(s.length_s)} s`),
        h("td", {}, differs ? h("div", {},
          h("label", { cls: "csx-row" }, h("input", { type: "checkbox", checked: !!st.accept[s.id], onchange: (e) => { st.accept[s.id] = e.target.checked; } }), h("span", { cls: "csx-dim" }, "Use the new wording")),
          h("div", {}, wordDiff(h, s.title, imp.title)), h("div", { cls: "csx-dim" }, wordDiff(h, s.action, imp.action)))
          : h("div", {}, h("div", {}, s.title), h("div", { cls: "csx-dim" }, s.action)),
          lints.map((i) => h("div", { cls: "csx-warn" }, i.message))));
    });
    out.append(
      h("div", { cls: "csx-tablewrap" }, h("table", { cls: "csx-table csx-plan-table" }, h("tr", {}, ["Shot", "Job", "Size and move", "Length", "What happens"].map((x) => h("th", {}, x))), rows)),
      (j.notes || []).length ? h("ul", { cls: "csx-notes" }, j.notes.map((n) => h("li", {}, n))) : null);
    applyBtn.disabled = false; applyBtn.lastChild.textContent = `Add these ${j.shots.length} shots`;
    improveBtn.disabled = false;
  };

  const lab = (list, v) => (list || []).find((o) => o.value === v)?.label || v || "";
  const spk = (r) => phName((p.cast || []).find((c) => c.id === r)?.name || r || "");
  const OUT = { yes: "Yes: they get what they want", no: "No: they fail", "yes-but": "Yes, but it costs something", "no-and": "No, and it gets worse" };
  const cardEl = (id) => {
    const c = st.cards.byId[id], s = c.shot, k = c.card, f = fnInfo(vocab, s.function);
    const stateTxt = { new: "To review", kept: "Kept", edited: "Kept (edited)", skipped: "Left out" }[c.state];
    const btn = (txt, ic, fn, on, dis) => h("button", { cls: (on ? "csx-on " : "") + "csx-dbtn", disabled: !!dis, onclick: fn }, iconEl(ic, 14), txt);
    const re = () => { draw(); };
    const edit = c.editing ? (() => {
      const t = h("input", { value: s.title || "", "aria-label": "Title" }), a = h("textarea", { rows: 3, "aria-label": "What happens" }); a.value = s.action || "";
      const sz = h("select", { "aria-label": "Shot size" }, (vocab.sizes || []).map((o) => h("option", { value: o.value, selected: o.value === s.size }, o.label)));
      const mv = h("select", { "aria-label": "Camera move" }, (vocab.moves || []).filter((o) => o.value !== "custom").map((o) => h("option", { value: o.value, selected: o.value === s.move }, o.label)));
      const ln = h("input", { type: "number", step: 0.1, min: 1, value: s.length_s, "aria-label": "Length in seconds" });
      return h("div", { cls: "csx-dedit" }, ctx.field("Title", t, true), ctx.field("What happens", a, true),
        h("div", { cls: "csx-planner-grid" }, ctx.field("Shot size", sz), ctx.field("Camera move", mv), ctx.field("Length in seconds", ln)),
        h("div", { cls: "csx-row" }, h("button", { cls: "csx-primary", onclick: () => {
          const x = (vocab.moves || []).find((o) => o.value === mv.value), y = (vocab.sizes || []).find((o) => o.value === sz.value);
          const patch = { title: t.value, action: a.value, size: sz.value, move: mv.value, length_s: parseFloat(ln.value) || s.length_s };
          if (mv.value !== s.move && x) Object.assign(patch, { camera_move: x.phrase, move_start: "", move_end: "", holds: "" });
          if (sz.value !== s.size && y) patch.framing = y.phrase;
          DL.edit(st.cards, id, patch); c.editing = false; re(); } }, iconEl("check", 14), "Use my edit"),
          h("button", { cls: "csx-ghost", onclick: () => { c.editing = false; re(); } }, "Cancel")));
    })() : null;
    return h("article", { cls: `csx-dcard csx-d-${c.state}`, "data-id": id, "aria-label": `Suggestion for ${id}` },
      h("div", { cls: "csx-row csx-dhead" }, f ? h("span", { cls: "csx-badge", style: { background: f.colour }, title: f.question }, f.badge) : null, h("b", {}, id),
        h("span", {}, `${lab(vocab.sizes, s.size)} · ${lab(vocab.angles, s.angle)}`), h("span", { cls: "csx-dim" }, lab(vocab.moves, s.move)),
        h("span", { cls: "csx-spacer" }), h("span", {}, `${fmtLen(s.length_s)} s`), h("span", { cls: `csx-dstate csx-dstate-${c.state}` }, stateTxt)),
      h("div", { cls: "csx-dtitle" }, s.title), h("div", { cls: "csx-dim" }, s.action),
      (s.dialogue || []).length ? h("div", { cls: "csx-dlines" }, s.dialogue.map((d) => h("div", {}, h("b", {}, spk(d.speaker) + ": "), `“${d.line}”`, d.action ? h("span", { cls: "csx-dim" }, ` · ${d.action}`) : null))) : null,
      h("div", { cls: "csx-chiprow csx-chiprow-tight" }, s.look_summary ? h("span", { cls: "csx-chip csx-look-chip", title: "Look: depth of field, air, light" }, s.look_summary) : null,
        (s.sfx || []).map((x) => h("span", { cls: "csx-chip", title: "Sound effect cue (suggested)" }, iconEl("audio-lines", 11), x.prompt)),
        st.plan.world_aware ? shotChips(ctx, s, { side: true }) : null),
      k.why ? h("div", { cls: "csx-dwhy" }, h("b", {}, "Why: "), k.why) : null,
      (k.fixed || []).length ? h("div", { cls: "csx-dfix" }, iconEl("check", 13), h("span", {}, h("b", {}, "Fixed by self-check: "), k.fixed.join("; "), ".")) : null,
      (k.warnings || []).map((w) => h("div", { cls: "csx-warn csx-dwarn" }, iconEl("triangle-alert", 13), w)),
      edit,
      h("div", { cls: "csx-row csx-dbtns" },
        btn("Keep", "check", () => { DL.keep(st.cards, id); re(); }, c.state === "kept"),
        btn("Edit", "pencil", () => { c.editing = !c.editing; re(); }, c.state === "edited"),
        btn("Other idea", "wand", async (e) => {
          e.currentTarget.disabled = true; status.className = "csx-dim"; status.textContent = `Looking for another idea for ${id}...`;
          const r = await ctx.POST("/cs/api/director/other", { name: S.name, project: S.p, shot: s, idea: idea.value, scene_id: osc ? osc.id : undefined, use_ai: useAI.checked });
          if (!r.ok) { status.textContent = r.error || "No other idea this time."; status.className = "csx-warn"; re(); return; }
          DL.replace(st.cards, id, r.shot, r.card); status.textContent = `${id}: ${r.card.why || "another idea"}`; re(); }),
        btn("Leave out", "x", () => { DL.skip(st.cards, id); re(); }, c.state === "skipped"),
        h("span", { cls: "csx-spacer" }),
        btn("Undo", "rotate-ccw", () => { DL.undo(st.cards, id); re(); }, false, !c.hist.length)));
  };
  const drawCards = () => {
    const j = st.plan, sc = j.scene_card || {}, n = DL.counts(st.cards);
    const kv = (k, v) => v ? h("div", {}, h("div", { cls: "csx-dim csx-small" }, k), h("div", {}, v)) : null;
    out.append(
      h("section", { cls: "csx-dscene", "aria-label": "Scene card" },
        h("div", { cls: "csx-section-title" }, "Scene card", h("span", { cls: "csx-dim csx-small" }, j.source === "ollama" ? " · local AI" : " · rules")),
        h("div", { cls: "csx-dscene-grid" }, kv("Goal", sc.goal), kv("Turn", sc.turn), kv("Outcome", OUT[sc.outcome]), kv("Held still moment", sc.still_shot)),
        sc.adaptation_note ? h("div", { cls: "csx-dim csx-small" }, h("b", {}, "Adaptation note: "), sc.adaptation_note) : null),
      h("div", { cls: "csx-row csx-dbar" }, h("span", { cls: "csx-dim" }, `${n.kept} kept · ${n.open} to review · ${n.skipped} left out`), h("span", { cls: "csx-spacer" }),
        h("button", { disabled: !n.open, onclick: () => { DL.keepAll(st.cards); draw(); } }, iconEl("check"), "Keep all")),
      h("div", { cls: "csx-dcards" }, st.cards.order.map(cardEl)),
      (j.notes || []).length ? h("ul", { cls: "csx-notes" }, j.notes.map((x) => h("li", {}, x))) : null);
    applyBtn.disabled = !n.kept; applyBtn.lastChild.textContent = n.kept ? `Add ${n.kept} kept shot${n.kept === 1 ? "" : "s"}` : "Keep shots to add them";
    improveBtn.disabled = true; improveBtn.hidden = true;
  };

  improveBtn.onclick = async () => {
    const q = await ctx.GET("/cs/api/queue_state");
    if (!q.idle) { status.textContent = "ComfyUI is busy. Improve wording works only when the queue is empty."; status.className = "csx-warn"; return; }
    const model = p.settings?.planner?.ollama_model || "qwen3.5:9b";
    const ok = await ctx.confirmBox("Improve wording with local AI",
      `This asks the Ollama model ${model} on this computer to reword the titles and actions. It runs once, now.\n\n` +
      "Ollama must already be open; the app never starts it. The model loads into memory for about a minute and is unloaded afterwards. While it works, queueing in this app is paused.\n\nSizes, moves and lengths stay as planned. You choose which wording to keep.", "Improve wording");
    if (!ok) return;
    improveBtn.disabled = true; S.improving = true; status.className = "csx-dim"; status.textContent = "The local AI is rewording the shots...";
    try {
      const r = await ctx.POST("/cs/api/plan_scene/improve", { name: S.name, idea: idea.value, shots: st.plan.shots, model });
      if (!r.ok) {
        const why = { offline: "Ollama is not running. Open Ollama, then try again.", timeout: "The local AI took too long. The rule-based plan is unchanged.", busy: r.error, invalid: "The local AI answer was not usable. The rule-based plan is unchanged." }[r.reason] || r.error;
        status.textContent = why; status.className = "csx-warn"; return;
      }
      st.improved = r.shots; st.accept = Object.fromEntries((r.changed || []).map((c) => [c.id, true]));
      status.textContent = `${(r.changed || []).length} shots have new wording. Untick any you want to keep as planned.`;
      draw();
    } finally { S.improving = false; improveBtn.disabled = false; }
  };

  let resolveClose;
  const done = new Promise((r) => (resolveClose = r));
  applyBtn.onclick = async () => {
    if (!st.plan) return;
    if (S.dirty && !(await ctx.save({ quiet: true }))) return;
    const [md, sc] = mode.value.split(":");
    const scene = { ...st.plan.scene };
    if (md === "replace" || md === "scene") scene.id = isNaN(+sc) ? sc : +sc;
    if (md === "replace" && !(await ctx.confirmBox(`Replace scene ${sc}`, `The ${(p.shots || []).filter((s) => String(s.scene ?? 1) === sc).length} shots in scene ${sc} move to the archive inside the project file. A backup of the file is kept.`, "Replace scene", true))) return;
    const body = { name: S.name, shots: shotsNow(), scene, mode: md === "replace" ? "replace_scene" : "append", expect_mtime: S.mtime };
    if (md === "scene") body.mode = "append";
    let r = await ctx.POST("/cs/api/plan_scene/apply", body);
    if (r._status === 409 && await ctx.confirmBox("File changed on disk", r.error, "Add anyway", true)) r = await ctx.POST("/cs/api/plan_scene/apply", { ...body, overwrite: true });
    if (!r.ok) { status.textContent = r.error || "Could not add the shots."; status.className = "csx-warn"; return; }
    bg.remove(); resolveClose(r);
    await ctx.reload();
    ctx.toast(`Added ${r.added.length} shots${r.archived.length ? `; ${r.archived.length} archived` : ""}. A backup was kept.`, "pass");
  };

  const credit = h("div", { cls: "csx-credit" }, "Shot grammar adapted from ", h("a", { href: "https://github.com/smixs/visual-skills", target: "_blank", rel: "noopener" }, "Visual Skills"),
    " by Serge Shima (", h("a", { href: "https://sergeshima.com", target: "_blank", rel: "noopener" }, "sergeshima.com"), "), CC BY 4.0, changed for this app.");
  const close = () => { bg.remove(); resolveClose(null); };
  const modal = h("div", { cls: "csx-modal csx-planner", role: "dialog", "aria-label": "Plan scene" },
    h("div", { cls: "csx-row" }, h("h3", { style: { margin: 0 } }, osc ? `Plan shots for scene ${osc.id}${osc.slug ? " · " + osc.slug : ""}` : "Plan scene"), h("span", { cls: "csx-spacer" }),
      h("button", { cls: "csx-icon-btn csx-ghost", "aria-label": "Close", onclick: close }, iconEl("x"))),
    h("p", { cls: "csx-lede", style: { marginTop: "4px" } }, osc ? "The planner uses this scene's people, their marks on the World map and the cameras there, so who is in each shot, the camera spot and the lens are filled in. Nothing is generated."
      : "Write the scene in one sentence or paste a script. The director proposes the shots, camera moves, lengths, lines and sounds, checks them against the rules, and you keep what you like. Nothing is generated."),
    osc ? h("div", { cls: "csx-chiprow" }, (osc.needs?.cast || []).map((r) => { const q = refState(p, r, "cast"); return h("span", { cls: `csx-refchip csx-ref-mini csx-ref-${q.state}` }, q.name); }),
      osc.needs?.location ? (() => { const q = refState(p, osc.needs.location, "place"); return h("span", { cls: `csx-refchip csx-ref-mini csx-ref-place csx-ref-${q.state}` }, iconEl("map", 11), q.name); })() : null) : null,
    h("div", { cls: "csx-row csx-segrow", role: "group", "aria-label": "Plan from" }, srcBtns),
    (ideaBox.append(ctx.field("Scene in one sentence", idea, true),
      h("div", { cls: "csx-chiprow" }, h("button", { onclick: () => { idea.value = EXAMPLE_IDEA; runPlan(); } }, "Try: " + EXAMPLE_IDEA))), ideaBox),
    (scriptBox.append(ctx.field("Script (this scene or the whole thing)", script, true), ctx.field("", sceneSel),
      h("div", { cls: "csx-dim csx-small" }, "Spoken lines are placed on shots word for word; the director adds an action for each line and sound cues. Read on this computer.")), scriptBox),
    h("details", { style: { margin: "12px 0" } }, h("summary", { cls: "csx-dim", style: { cursor: "pointer" } }, "More options"),
      h("div", { cls: "csx-planner-grid", style: { marginTop: "12px" } },
        ctx.field("Who", who), ctx.field("Finds or reaches", what), ctx.field("Where", where),
        ctx.field("Story shape", arc), ctx.field("Number of shots", count), ctx.field("Target length in seconds", target),
        PD ? ctx.field("Something in the air", atm) : null, PD ? ctx.field("Depth of field", ap) : null,
        PD ? h("label", { cls: "csx-row csx-look-back" }, back, "Light from behind (backlight)") : null)),
    h("div", { cls: "csx-row csx-dir-row" }, h("label", { cls: "csx-row" }, useAI, "Use the local AI"), aiNote),
    h("div", { cls: "csx-row" }, dirBtn, planBtn, ctx.field("", mode), h("span", { cls: "csx-spacer" }), improveBtn, applyBtn),
    status, out, credit);
  const bg = h("div", { cls: "csx-modal-bg", onclick: (e) => { if (e.target === bg) close(); } }, modal);
  bg.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  document.body.append(bg);
  requestAnimationFrame(() => idea.focus());
  if (opts.autorun && idea.value.trim()) runPlan();
  return done;
}
