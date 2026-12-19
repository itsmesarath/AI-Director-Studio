// Outline, ?Name placeholders and binding on the client. Pure, no DOM (tested with node --test).
// Mirrors cs_outline.py so the chips update instantly; the server stays the source of truth for planning.
export const isPh = (r) => typeof r === "string" && r.startsWith("?");
export const phName = (r) => (isPh(r) ? r.slice(1).trim() : String(r ?? ""));
export const makePh = (n) => { const s = String(n ?? "").replace(/^\?+/, "").replace(/\s+/g, " ").trim(); return s ? "?" + s : ""; };
const norm = (t) => String(t ?? "").trim().toLowerCase().replace(/\s+/g, " ").replace(/^(the|a|an) /, "");
export const slugId = (t) => String(t ?? "").toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 40) || "new";
const cid = (c) => (c && typeof c === "object" ? c.id : c);

export function resolveCast(p, ref) {
  if (!ref) return null;
  const cast = (p && p.cast) || [];
  if (!isPh(ref)) return cast.some((c) => c.id === ref) ? ref : null;
  const n = norm(phName(ref));
  for (const c of cast) if (n && [norm(c.id), norm(c.name), norm(String(c.flow_name || "").replace(/^@/, "")), norm(slugId(c.name))].includes(n)) return c.id;
  const re = new RegExp("\\b" + n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b");
  const hits = cast.filter((c) => n && re.test(norm(c.name)));
  return hits.length === 1 ? hits[0].id : null;
}

export function resolveLocation(p, ref) {
  if (!ref) return null;
  const world = (p && p.world) || [];
  if (!isPh(ref)) return world.some((w) => w.id === ref) ? ref : null;
  const n = norm(phName(ref));
  for (const w of world) if (n && [norm(w.id), norm(w.name), norm(slugId(w.name))].includes(n)) return w.id;
  const re = new RegExp("\\b" + n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b");
  const hits = world.filter((w) => n && re.test(norm(w.name)));
  return hits.length === 1 ? hits[0].id : null;
}

// {ref, name, kind: "cast"|"place", state: "ready"|"bindable"|"missing"}
export function refState(p, ref, kind = "cast") {
  const id = kind === "cast" ? resolveCast(p, ref) : resolveLocation(p, ref);
  let name = phName(ref);
  if (id) {
    const item = (kind === "cast" ? p.cast : p.world).find((x) => x.id === id);
    if (!isPh(ref)) name = (item && item.name) || id;
  }
  return { ref, id, name, kind, state: id ? (isPh(ref) ? "bindable" : "ready") : "missing" };
}

export function shotWaits(p, s) {
  const out = [];
  for (const c of (s && s.cast) || []) { const r = cid(c); if (r && (isPh(r) || !resolveCast(p, r))) out.push(phName(r)); }
  const loc = s && s.location;
  if (loc && (isPh(loc) || !resolveLocation(p, loc))) out.push(phName(loc));
  return out;
}

// Everything still waiting for a Cast card or a World place, with where it is used.
export function waiting(p) {
  const cast = new Map(), places = new Map();
  const add = (m, ref, where) => {
    const k = phName(ref).toLowerCase(); if (!k) return;
    if (!m.has(k)) m.set(k, { name: phName(ref), ref: makePh(phName(ref)), scenes: [], shots: [] });
    const e = m.get(k); const list = where[0] === "shot" ? e.shots : e.scenes;
    if (!list.includes(where[1])) list.push(where[1]);
  };
  for (const sc of (p && p.scenes) || []) {
    const n = sc.needs || {};
    for (const r of n.cast || []) if (r && (isPh(r) || !resolveCast(p, r))) add(cast, r, ["scene", sc.id]);
    if (n.location && (isPh(n.location) || !resolveLocation(p, n.location))) add(places, n.location, ["scene", sc.id]);
  }
  for (const s of (p && p.shots) || []) {
    for (const c of s.cast || []) { const r = cid(c); if (r && (isPh(r) || !resolveCast(p, r))) add(cast, r, ["shot", s.id]); }
    if (s.location && (isPh(s.location) || !resolveLocation(p, s.location))) add(places, s.location, ["shot", s.id]);
  }
  const fin = (m, kind) => [...m.values()].map((e) => ({ ...e, bindable: !!(kind === "cast" ? resolveCast(p, e.ref) : resolveLocation(p, e.ref)) }));
  return { cast: fin(cast, "cast"), places: fin(places, "place") };
}

// Replace ?Name with ids that now match. Mutates p; returns the list of changes.
export function bindAll(p) {
  const ch = [];
  for (const sc of p.scenes || []) {
    const n = sc.needs || (sc.needs = { cast: [], location: "" });
    n.cast = (n.cast || []).map((r) => { const id = isPh(r) ? resolveCast(p, r) : null; if (id) ch.push(`Scene ${sc.id}: ${phName(r)} → ${id}`); return id || r; });
    if (isPh(n.location)) { const id = resolveLocation(p, n.location); if (id) { ch.push(`Scene ${sc.id}: ${phName(n.location)} → ${id}`); n.location = id; } }
    const bl = sc.blocking || {};
    for (const k of Object.keys(bl)) if (isPh(k)) { const id = resolveCast(p, k); if (id && !(id in bl)) { bl[id] = bl[k]; delete bl[k]; } }
  }
  for (const s of p.shots || []) {
    s.cast = (s.cast || []).map((c) => (typeof c === "string" ? { id: c, position: "" } : c));
    for (const c of s.cast) if (isPh(c.id)) { const id = resolveCast(p, c.id); if (id) { ch.push(`${s.id}: ${phName(c.id)} → ${id}`); c.id = id; } }
    if (isPh(s.location)) { const id = resolveLocation(p, s.location); if (id) { ch.push(`${s.id}: ${phName(s.location)} → ${id}`); s.location = id; } }
    if (s.look_refs) for (const k of Object.keys(s.look_refs)) if (isPh(k)) { const id = resolveCast(p, k); if (id) { s.look_refs[id] = s.look_refs[k]; delete s.look_refs[k]; } }
  }
  return ch;
}

export function nextSceneId(p) {
  const ids = [...((p && p.scenes) || []).map((s) => parseInt(s.id)), ...((p && p.shots) || []).map((s) => parseInt(s.scene))].filter((n) => Number.isFinite(n));
  return (ids.length ? Math.max(...ids) : 0) + 1;
}

// Add suggested / imported / template scenes to the outline. mode "add" keeps what is there.
export function addScenes(p, scenes, beats = [], logline = "") {
  p.scenes = p.scenes || [];
  p.outline = p.outline || { logline: "", beats: [] };
  if (logline && !p.outline.logline) p.outline.logline = logline;
  const used = new Set(p.scenes.map((s) => String(s.id)));
  const remap = {};
  let nx = nextSceneId(p);
  for (const sc of scenes) {
    let id = sc.id;
    if (used.has(String(id))) { id = nx++; }
    nx = Math.max(nx, (parseInt(id) || 0) + 1);
    remap[String(sc.id)] = id; used.add(String(id));
    p.scenes.push({ title: "", idea: "", slug: "", target_s: null, needs: { cast: [], location: "" }, blocking: {}, look_at: "", axis: null,
      arc: "", pattern: "", rhythm: "", geography: "", anchors: { emotion: "", motif: "", object: "", break: "", final_image: "" }, ...sc, id });
  }
  for (const b of beats) p.outline.beats.push({ ...b, id: `b${p.outline.beats.length + 1}`, scene: remap[String(b.scene)] ?? b.scene });
  return Object.values(remap);
}

export function outlineState(p) {
  const scenes = (p && p.scenes) || [];
  const planned = scenes.filter((sc) => (sc.needs && ((sc.needs.cast || []).length || sc.needs.location)) || sc.slug);
  const has = !!(p && p.outline && String(p.outline.logline || "").trim()) || planned.length > 0;
  return { done: has && planned.length > 0, todo: has ? 0 : 1, scenes: planned.length };
}

// Mean of known blocking marks; the action line from the first two marked characters.
export function sceneAxis(p, sc) {
  if (!sc) return null;
  const ax = sc.axis;
  if (ax && Array.isArray(ax.a) && Array.isArray(ax.b) && !ax.derived && (ax.a[0] !== ax.b[0] || ax.a[1] !== ax.b[1])) return { a: ax.a.map(Number), b: ax.b.map(Number), derived: false };
  const bl = sc.blocking || {};
  const refs = [...((sc.needs && sc.needs.cast) || [])];
  for (const k of Object.keys(bl)) if (!refs.includes(k)) refs.push(k);
  const pts = [];
  for (const r of refs) {
    let xy = bl[r];
    if (!xy) { const id = resolveCast(p, r); if (id && bl[id]) xy = bl[id]; }
    if (!xy) for (const k of Object.keys(bl)) if (isPh(k) && isPh(r) && norm(phName(k)) === norm(phName(r))) xy = bl[k];
    if (xy) pts.push(xy.map(Number));
    if (pts.length === 2) break;
  }
  if (pts.length === 2 && (pts[0][0] !== pts[1][0] || pts[0][1] !== pts[1][1])) return { a: pts[0], b: pts[1], derived: true };
  return null;
}
