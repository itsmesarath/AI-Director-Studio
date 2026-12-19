// The beginner step bar. Pure functions, no DOM.
// v3: Outline comes first (scenes, who is in them, where). Shots are planned after Cast and World,
// so the planner knows the people, the places and the cameras. The step id "story" is kept for links.
import { outlineState, waiting } from "./outline_logic.js";
import { readiness as sceneReadiness } from "./scene_logic.js";

export const STEPS = [
  { id: "outline", label: "Outline", views: ["outline"] },
  { id: "cast", label: "Cast", views: ["cast"] },
  { id: "world", label: "World", views: ["world"] },
  { id: "scenes", label: "Scenes", views: ["scenes"] }, // v2: each scene's images (place, objects, characters) and prompt
  { id: "story", label: "Plan shots", views: ["story", "script"] },
  { id: "dialogue", label: "Dialogue", views: ["dialogue"] },
  { id: "frames", label: "Frames", views: ["frames"] },
  { id: "animate", label: "Animate", views: ["animate", "long"] },
  { id: "sound", label: "Sound", views: ["sound"] },
  { id: "check", label: "Check", views: ["check"] },
  { id: "export", label: "Export", views: ["assemble"] },
];

// v1 tab names still work in links (?cs=script) and in saved state
export const ALIASES = { project: "settings", script: "script", assemble: "assemble", long: "long", export: "assemble" };

export function viewFor(tab) {
  if (!tab) return "story";
  if (ALIASES[tab]) return ALIASES[tab];
  return tab;
}

export function stepOf(view) {
  const v = viewFor(view);
  const s = STEPS.find((x) => x.id === v || x.views.includes(v));
  return s ? s.id : null; // settings has no step
}

export function stepView(stepId) {
  const s = STEPS.find((x) => x.id === stepId);
  return s ? s.views[0] : "story";
}

const has = (v) => v !== undefined && v !== null && String(v).trim() !== "";

export function stepState(p) {
  const shots = (p && p.shots) || [];
  const cast = (p && p.cast) || [];
  const world = (p && p.world) || [];
  const n = (f) => shots.filter(f).length;
  const st = {};
  const os = outlineState(p);
  const wt = waiting(p || {});
  st.outline = { done: os.done || shots.length > 0, todo: os.done || shots.length ? 0 : 1 };
  st.story = { done: shots.length > 0 && n((s) => has(s.action) || has(s.title)) === shots.length, todo: shots.length ? n((s) => !has(s.action) && !has(s.title)) : 1 };
  st.cast = { done: cast.length > 0 && cast.every((c) => c.identity_locked) && !wt.cast.some((e) => !e.bindable), todo: (cast.length ? cast.filter((c) => !c.identity_locked).length : 1) + wt.cast.filter((e) => !e.bindable).length, empty: !cast.length, waiting: wt.cast.filter((e) => !e.bindable).map((e) => e.name) };
  const placeOk = (w) => has(w.master_plate) || Object.values(w.standpoints || {}).some((sp) => has(sp.set_frame));
  st.world = { done: world.length > 0 && world.every(placeOk) && !wt.places.some((e) => !e.bindable), todo: (world.length ? world.filter((w) => !placeOk(w)).length : 1) + wt.places.filter((e) => !e.bindable).length, empty: !world.length, waiting: wt.places.filter((e) => !e.bindable).map((e) => e.name) };
  // v4: every line has a chosen take; Sound is done once a mix exists (or there is nothing to mix)
  const lines = shots.flatMap((s) => (s.dialogue || []).filter((d) => d && has(d.line)));
  const untaken = lines.filter((d) => !has(d.take)).length;
  st.dialogue = { done: untaken === 0, todo: untaken };
  const mixed = !!(p && p.audio && p.audio.last_mix);
  st.sound = { done: mixed || (!lines.length && !shots.some((s) => (s.sfx || []).length) && !((p && p.audio && p.audio.music_cues) || []).length), todo: mixed ? 0 : 1 };
  st.frames = { done: shots.length > 0 && n((s) => has(s.start_frame)) === shots.length, todo: n((s) => !has(s.start_frame)) };
  st.animate = { done: shots.length > 0 && n((s) => (s.takes || []).some((t) => has(t.path))) === shots.length, todo: n((s) => !(s.takes || []).some((t) => has(t.path))) };
  st.check = { done: shots.length > 0 && n((s) => has(s.approved_take)) === shots.length, todo: n((s) => !has(s.approved_take)) };
  const exported = !!(p && (p.last_export || (p.settings && p.settings.export && p.settings.export.last) || (p.long_clip && p.long_clip.last_export)));
  st.export = { done: exported, todo: exported ? 0 : 1 };
  // v2 scenes are optional: only scenes with a place set count, so a first-frame project is never held up here
  const used = ((p && p.scenes) || []).filter((sc) => sc && sc.location);
  const notReady = used.filter((sc) => !sceneReadiness(sc, (p && p.library) || {}).ready).length;
  st.scenes = { done: notReady === 0, todo: notReady };
  return st;
}

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const names = (a) => (a.length <= 2 ? a.join(" and ") : `${a.slice(0, 2).join(", ")} and ${a.length - 2} more`);

// v7: "Next" follows the step you are on: the current step while it has work, else the step right after it.
// The first unfinished step anywhere is returned as `later` ("Still to do"), never as the Next target.
export function nextHint(p, cur) {
  const st = stepState(p);
  const todoText = (id) => {
    const t = st[id].todo;
    return {
      outline: "Write one line about your story, then suggest scenes",
      story: (p.shots || []).length ? `Describe ${plural(t, "shot", "shots")} that have no action yet` : "Describe your scene and plan the shots",
      cast: st.cast.waiting.length ? `Create ${names(st.cast.waiting)} in Cast` : st.cast.empty ? "Add your characters and lock their look" : `Lock the look of ${plural(t, "character", "characters")}`,
      world: st.world.waiting.length ? `Build ${names(st.world.waiting)} in World` : st.world.empty ? "Add a place and its set frame" : `Add a set frame for ${plural(t, "place", "places")}`,
      scenes: `Finish the images of ${plural(t, "scene", "scenes")} (place, objects, characters)`,
      dialogue: `Make voice takes for ${plural(t, "line", "lines")}`,
      sound: "Add music and effects, then make the mix",
      frames: `Make start frames for ${plural(t, "shot", "shots")}`,
      animate: `Animate ${plural(t, "shot", "shots")}, drafts first`,
      check: `Check and approve ${plural(t, "take", "takes")}`,
      export: "Export the finished video",
    }[id];
  };
  const first = STEPS.find((s) => !st[s.id].done);
  const later = first ? { step: first.id, label: first.label, text: todoText(first.id) } : null;
  const i = STEPS.findIndex((s) => s.id === cur);
  if (i < 0) {
    if (!first) return { step: "export", label: "Export", text: "Every step is done. Export again whenever you change a shot.", later: null };
    return { ...later, later: null };
  }
  if (!st[STEPS[i].id].done) return { step: STEPS[i].id, label: STEPS[i].label, text: todoText(STEPS[i].id), current: true, later: later && later.step !== STEPS[i].id ? later : null };
  const nx = STEPS[i + 1];
  if (!nx) return { step: "export", label: "Export", text: first ? "This step is done." : "Every step is done. Export again whenever you change a shot.", later };
  const text = st[nx.id].done ? `Done here. Go on to ${nx.label}` : todoText(nx.id);
  return { step: nx.id, label: nx.label, text, later: later && later.step !== nx.id ? later : null };
}
