// v5 image + profile logic (pure, tested in tests/js/v5.test.mjs).
export const CONFIRM = "GENERATE";
export const BADGE_LABEL = { green: "Apache/MIT", amber: "conditions apply", red: "blocked" };
export function badgeClass(b) { return b === "green" ? "csx-pass" : b === "amber" ? "csx-warn" : "csx-fail"; }
export function enginesFor(engines, step) { return (engines || []).filter((e) => (e.steps || []).includes(step)); }
// A red (territory / non-commercial) engine is usable only when the server says so, which needs the written authorization
// stored in the project (settings.licence_authorizations). Without it the server reports usable: false.
export function canGenerate(e) { if (!e) return [false, "pick an engine"]; if (e.usable) return [true, ""]; return [false, e.why || (e.badge === "red" ? "licence blocks this engine" : "not ready")]; }
export function typedOk(text) { return String(text || "").trim() === CONFIRM; }
export function rerollsLeft(jobs, target, cap = 2) { return Math.max(0, cap - (jobs || []).filter((j) => j.target === target && j.op === "reroll").length); }
export function licenceLine(e) {
  const l = (e && e.licence) || {};
  const ob = (l.obligations || []).map((o) => o.replace(/_/g, " ")).join(", ");
  return `${l.licence_id || "?"}${l.commercial && l.commercial !== "yes" ? " · commercial: " + l.commercial.replace("cap:", "under US$") : ""}${ob ? " · " + ob : ""}`;
}
export function profileRowsSummary(rows) {
  const c = { pass: 0, warn: 0, fail: 0 };
  for (const r of rows || []) if (c[r.verdict] !== undefined) c[r.verdict]++;
  return c;
}
export function assetOf(p, target) { return ((p && p.image_assets) || []).find((a) => a.target === target) || null; }
export function targetFor(step, ids) {
  const s = (x) => String(x || "x").replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "") || "x";
  if (step === "cast") return `cast/${s(ids.cast)}/${s(ids.view_id || "view")}`;
  if (step === "world") return `world/${s(ids.world)}/${s(ids.new_standpoint || ids.standpoint || "view")}`;
  return `frames/${s(ids.shot)}/${s(ids.which || "start")}`;
}
export function activeProfile(loc, sp) {
  const ps = ((loc && loc.profiles) || []).filter((x) => x.standpoint === sp);
  if (!ps.length) return null;
  const locked = ps.filter((x) => x.locked);
  return (locked.length ? locked : ps).reduce((a, b) => ((b.version || 0) > (a.version || 0) ? b : a));
}
