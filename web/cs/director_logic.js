// v7 AI director: card state for the Plan scene dialog and the drawer's "Fill blanks". Pure, no DOM (node --test).
// Every suggestion is a card: Keep · Edit · Other idea · Leave out, each with its own Undo (one step per suggestion).
const clone = (x) => JSON.parse(JSON.stringify(x));

export function initCards(plan) {
  const cards = Object.fromEntries((plan.cards || []).map((c) => [c.shot, c]));
  const order = (plan.shots || []).map((s) => s.id);
  const byId = {};
  for (const s of plan.shots || []) byId[s.id] = { shot: clone(s), card: clone(cards[s.id] || { shot: s.id, why: "", fixed: [], warnings: [] }), state: "new", hist: [] };
  return { order, byId };
}
const push = (c) => c.hist.push({ shot: clone(c.shot), card: clone(c.card), state: c.state });
export function keep(cs, id) { const c = cs.byId[id]; if (!c || c.state === "kept") return false; push(c); c.state = "kept"; return true; }
export function skip(cs, id) { const c = cs.byId[id]; if (!c || c.state === "skipped") return false; push(c); c.state = "skipped"; return true; }
export function keepAll(cs) { let n = 0; for (const id of cs.order) if (cs.byId[id].state === "new" && keep(cs, id)) n++; return n; }
export function edit(cs, id, patch) {
  const c = cs.byId[id]; if (!c) return false;
  push(c); c.shot = { ...c.shot, ...patch, planner: { ...(c.shot.planner || {}), edited: true } }; c.state = "edited"; return true;
}
export function replace(cs, id, shot, card) { const c = cs.byId[id]; if (!c) return false; push(c); c.shot = clone(shot); c.card = clone(card || c.card); c.state = "new"; return true; }
export function undo(cs, id) { const c = cs.byId[id]; if (!c || !c.hist.length) return false; const h = c.hist.pop(); c.shot = h.shot; c.card = h.card; c.state = h.state; return true; }
export function keptShots(cs) { return cs.order.map((id) => cs.byId[id]).filter((c) => c.state === "kept" || c.state === "edited").map((c) => { const s = clone(c.shot); delete s.look_summary; return s; }); }
export function counts(cs) {
  const st = cs.order.map((id) => cs.byId[id].state);
  return { kept: st.filter((x) => x === "kept" || x === "edited").length, open: st.filter((x) => x === "new").length, skipped: st.filter((x) => x === "skipped").length, total: st.length };
}

// ---- drawer "Fill blanks": only fields that are Not set. Returns the undo record, or null when refused.
export const isSet = (v) => !(v === undefined || v === null || v === "" || (Array.isArray(v) && !v.length));
export function applyFill(shot, sug) {
  if (sug.field === "aperture" ? "aperture" in shot : isSet(shot[sug.field])) return null; // never overwrite
  const rec = { field: sug.field, had: sug.field in shot, before: shot[sug.field] };
  shot[sug.field] = sug.value;
  shot.planner = { ...(shot.planner || {}), filled: [...new Set([...((shot.planner || {}).filled || []), sug.field])] };
  return rec;
}
export function undoFill(shot, rec) {
  if (!rec) return false;
  if (rec.had) shot[rec.field] = rec.before; else delete shot[rec.field];
  if (shot.planner && shot.planner.filled) shot.planner.filled = shot.planner.filled.filter((f) => f !== rec.field);
  return true;
}

export function sourceLine(j) {
  const st = j.stats || [];
  if (j.source === "ollama" && st.length) {
    const wall = st.reduce((a, x) => a + (x.wall_s || 0), 0);
    const vram = Math.max(...st.map((x) => x.vram_gb || 0));
    return `Planned by the local AI (${st[0].model}) in ${Math.round(wall)} s${st.length > 1 ? " with a repair pass" : ""}${vram ? `, ${vram.toFixed(1)} GB on the GPU` : ""}${st.some((x) => x.spilled) ? ". Part of it ran on the CPU, so it was slow" : ""}.`;
  }
  return "Planned by the director's rules and checked." + (j.fallback ? " " + j.fallback : "");
}

// ---- chat changes and the Fix button: a list of {shot, field, from, to} applied to the project as one Undo step
export const FIELD_LABEL = { function: "Story job", job: "Changes", size: "Shot size", angle: "Camera height", move: "Camera move", move_reason: "Why the camera moves",
  beat: "Beat", emotion: "Feeling", eye_trace: "Where the eye goes", aperture: "Depth of field", title: "Title", action: "What happens", length_s: "Length (s)",
  atmosphere: "Something in the air", screen_direction: "Screen direction" };
const LISTS = { function: "functions", job: "jobs", size: "sizes", angle: "angles", move: "moves" };
export function applyChanges(project, changes) {
  const recs = [];
  for (const c of changes || []) {
    const s = ((project || {}).shots || []).find((x) => x.id === c.shot);
    if (!s || !c.field || c.field === "id") continue;
    recs.push({ shot: c.shot, field: c.field, had: c.field in s, before: s[c.field] });
    s[c.field] = c.to === undefined ? c.to : clone(c.to);
  }
  return recs;
}
export function undoChanges(project, recs) {
  for (const r of [...(recs || [])].reverse()) {
    const s = ((project || {}).shots || []).find((x) => x.id === r.shot);
    if (!s) continue;
    if (r.had) s[r.field] = r.before; else delete s[r.field];
  }
  return true;
}
export const visibleChanges = (changes) => (changes || []).filter((c) => c.field in FIELD_LABEL);
export const shotsOf = (changes) => [...new Set((changes || []).map((c) => c.shot))];
export function changeLine(c, vocab) {
  const list = (vocab || {})[LISTS[c.field]] || null;
  const lab = (v) => (v === undefined || v === null || v === "" ? "Not set" : (list && list.find((o) => o.value === v)?.label) || String(v));
  return `${c.shot} \u00b7 ${FIELD_LABEL[c.field] || c.field}: ${lab(c.from)} \u2192 ${lab(c.to)}`;
}
