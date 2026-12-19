// v2 scenes: pure helpers for the Scenes step (no DOM). Mirrors cs_scenes.py where it matters (readiness, plate choice).
export const TYPES = ["plate", "object", "character", "continuity", "keyframe", "style"];
export const PREFIX = { plate: "PL_", object: "OB_", character: "CH_", continuity: "CT_", keyframe: "KF_", style: "ST_" };
export const ROLE_LABEL = { location: "Place", prop: "Object", character: "Character", continuity: "Continuity", style: "Style" };
export const STATUS_LABEL = { to_generate: "needs an image", draft: "draft", approved: "approved", rejected: "rejected" };
export const FRAMINGS = ["FULL", "CLOSE", "WIDE", "HANDS"];
export const PROMPT_FIELDS = [
  ["lighting", "Lighting (if the episode has no light sentence for this scene)"],
  ["lighting_change", "Change during the clip (for example: brightens slightly, never to daylight)"],
  ["ambience", "Ambience (mist, rain, dust, background motion)"],
  ["direction", "Direction notes (what the scene is for)"],
  ["sfx", "Sound (ambient effects; no speech, no music)"],
];

export function suggestId(type, name) {
  const s = String(name || "").toUpperCase().replace(/[^A-Z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "NEW";
  return (s.startsWith(PREFIX[type]) ? s : PREFIX[type] + s).slice(0, 64);
}

export const assetsOf = (lib, type) => Object.values((lib && lib.assets) || {}).filter((a) => a.type === type).sort((a, b) => a.id.localeCompare(b.id));

export function approvedVersion(a) {
  if (!a) return null;
  return (a.versions || []).find((v) => v.version === a.approved_version && v.status === "approved") || null;
}

export function shownVersion(a) {
  // the approved one if any, else the newest
  return approvedVersion(a) || (a && (a.versions || []).slice(-1)[0]) || null;
}

export function plateFor(scene, lib) {
  let best = null;
  for (const a of assetsOf(lib, "plate")) {
    if (a.location && a.location === scene.location) {
      if (a.light === scene.light) return a.id;
      best = best || a.id;
    }
  }
  return best;
}

const charId = (c) => (c && typeof c === "object" ? c.asset : c);

export function readiness(scene, lib) {
  const block = [], warn = [];
  const assets = (lib && lib.assets) || {};
  if (!scene.location) block.push("no place set for this scene");
  const need = [];
  if (scene.location) {
    const pl = plateFor(scene, lib);
    if (!pl) block.push(`no plate for ${scene.location} / ${scene.light || "any light"} yet`);
    else need.push(pl);
  }
  for (const o of scene.objects || []) need.push(o);
  for (const c of scene.characters || []) if (charId(c)) need.push(charId(c));
  for (const id of need) {
    const a = assets[id];
    if (!a) block.push(`${id} is not in the library`);
    else if (!approvedVersion(a)) block.push(`${id} has no approved image (${a.status})`);
    else if (!a.locked) warn.push(`${id} is approved but not locked`);
  }
  const ct = scene.continuity || {};
  if ((ct.use === "reference" || ct.use === "start_frame") && !ct.asset) block.push("continuity is on but no frame from the previous scene has been taken yet");
  return { ready: !block.length, block, warn };
}

export function shotsOf(p, scene) {
  return ((p && p.shots) || []).filter((s) => String(s.scene) === String(scene.id))
    .sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
}

export function sceneSummary(p, scene) {
  const shots = shotsOf(p, scene);
  const len = shots.reduce((t, s) => t + (parseFloat(s.length_s) || 0), 0);
  const r = readiness(scene, (p && p.library) || {});
  return { id: scene.id, title: scene.title || `Scene ${scene.id}`, shots: shots.length, length_s: Math.round(len * 10) / 10, ready: r.ready, todo: r.block.length };
}

// slot list as rows for display; refs come from the server's /cs/api/scene/slots
export function slotRows(scene, lib) {
  return (scene.references || []).map((r) => {
    const a = ((lib && lib.assets) || {})[r.asset];
    return { slot: r.slot, asset: r.asset, role: r.role, label: ROLE_LABEL[r.role] || r.role, name: a ? a.name : r.asset, ok: !!approvedVersion(a), file: r.file || "full", version: r.version };
  });
}

export function moveSlot(order, from, to) {
  const o = order.slice();
  if (from < 0 || from >= o.length || to < 0 || to >= o.length) return o;
  const [x] = o.splice(from, 1);
  o.splice(to, 0, x);
  return o;
}

export function budgetNote(n) {
  if (n > 9) return { level: "fail", text: `${n} images: the limit is 9` };
  if (n > 5) return { level: "warn", text: `${n} images: above the budget of 5` };
  return null;
}

// add or remove an id in a scene list (objects) or a character entry, returns a new array
export function toggleIn(list, id, on) {
  const ids = (list || []).map(charId);
  if (on && !ids.includes(id)) return [...(list || []), typeof (list || [])[0] === "object" ? { asset: id } : id];
  if (!on) return (list || []).filter((x) => charId(x) !== id);
  return list || [];
}

export function charactersAsEntries(list) {
  return (list || []).map((c) => (typeof c === "object" ? c : { asset: c }));
}

export function checkLines(v) {
  return ((v && v.checks) || []).filter((c) => c.level !== "info").map((c) => `${c.level === "block" ? "Blocked" : "Note"}: ${c.text}`);
}

// ---- milestone 4: which approved images a new one must be made from (mirrors cs_recipes.related)
const stem = (id) => String(id).split("_")[1] || id;
export function relatedOf(lib, a) {
  return Object.values((lib && lib.assets) || {}).filter((o) => o.id !== a.id && o.type === a.type && approvedVersion(o) &&
    (a.type === "plate" ? (o.location && o.location === a.location) : (a.type === "character" || a.type === "object") ? stem(o.id) === stem(a.id) : false))
    .map((o) => o.id).sort();
}
export const RECIPE_LABEL = {
  master_plate: "Master plate (the place from its layout sentence)", plate_variant: "Plate variant (same place, other light or angle)",
  character_sheet: "Character sheet (one figure, grey background)", character_state: "Character state (same character, changed)",
  face_closeup: "Face close-up from the sheet", object_sheet: "Object sheet (alone, grey background)", object_variant: "Object variant (same object, changed)",
  keyframe: "Keyframe (place + characters + objects)", edit: "Edit one thing in the approved image",
};
const BY_TYPE = { plate: ["master_plate", "plate_variant"], character: ["character_sheet", "character_state", "face_closeup"], object: ["object_sheet", "object_variant"], keyframe: ["keyframe"] };
export function recipeChoices(lib, a) {
  const rel = relatedOf(lib, a);
  const own = !!approvedVersion(a);
  const list = (BY_TYPE[a.type] || []).concat(own ? ["edit"] : []);
  const needsParent = { plate_variant: 1, character_state: 1, face_closeup: 1, object_variant: 1, keyframe: 1, edit: 1 };
  const fromScratch = { master_plate: 1, character_sheet: 1, object_sheet: 1 };
  const def = rel.length ? list.find((r) => needsParent[r] && r !== "edit" && r !== "face_closeup") : own ? "edit" : list.find((r) => fromScratch[r]);
  return { list, def: def || list[0], related: rel, scratchNeedsNewDesign: rel.length > 0 };
}
