// v7 Guided mode: 7 plain steps over the same views, one primary button each. Pure, no DOM (node --test).
// Guided is on for new projects (settings.ui.guided) and can be switched per project in this browser.
import { STEPS, stepState, viewFor } from "./steps.js";

export const GUIDED = [
  { id: "g_story", label: "Story", views: ["outline"], from: ["outline"], primary: { text: "Plan scenes from my story", action: "outline" },
    help: "Write one line about your story or paste a script. The app suggests the scenes." },
  { id: "g_people", label: "People", views: ["cast"], from: ["cast"], primary: { text: "Add the people", action: "cast" },
    help: "Add everyone in the story and lock how they look, so every shot shows the same person." },
  { id: "g_places", label: "Places", views: ["world", "scenes"], from: ["world", "scenes"], primary: { text: "Add the places", action: "world" },
    help: "Add each place, its set picture and the camera spots." },
  { id: "g_shots", label: "Shots", views: ["story", "dialogue"], from: ["story", "dialogue"], primary: { text: "Plan my shots", action: "plan" },
    help: "The director plans the shots, the lines and the sounds. Keep, edit or ask for another idea." },
  { id: "g_pictures", label: "Pictures", views: ["frames"], from: ["frames"], primary: { text: "Make start pictures…", action: "frames" },
    help: "Each shot needs a start picture. Nothing is made until you confirm." },
  { id: "g_video", label: "Video", views: ["animate", "check"], from: ["animate", "check"], primary: { text: "Make draft videos…", action: "animate" },
    help: "Make a draft of each shot, then check it. Every run asks you first." },
  { id: "g_finish", label: "Finish", views: ["sound", "assemble"], from: ["sound", "export"], primary: { text: "Finish and export…", action: "assemble" },
    help: "Add music and effects, then export the film." },
];

export function isGuided(p, stored) {
  if (stored === "1") return true;
  if (stored === "0") return false;
  return !!(p && p.settings && p.settings.ui && p.settings.ui.guided);
}

const fullStepOf = (view) => { const v = viewFor(view); const s = STEPS.find((x) => x.id === v || x.views.includes(v)); return s ? s.id : null; };

export function guidedStepOf(view) {
  const full = fullStepOf(view);
  const g = GUIDED.find((x) => x.views.includes(viewFor(view)) || (full && x.from.includes(full)));
  return g ? g.id : null;
}
export function guidedView(id) { const g = GUIDED.find((x) => x.id === id); return g ? g.views[0] : "outline"; }

export function guidedState(p) {
  const st = stepState(p);
  const all = (ids) => ids.every((i) => st[i] && st[i].done);
  return {
    g_story: { done: all(["outline"]) }, g_people: { done: all(["cast"]) }, g_places: { done: all(["world"]) },
    g_shots: { done: all(["story"]) }, g_pictures: { done: all(["frames"]) }, g_video: { done: all(["animate", "check"]) },
    g_finish: { done: all(["export"]) },
  };
}

export function progress(p, cur) {
  const i = Math.max(0, GUIDED.findIndex((g) => g.id === cur));
  const st = guidedState(p);
  const done = GUIDED.filter((g) => st[g.id].done).length;
  return { index: i + 1, total: GUIDED.length, done, pct: Math.round((100 * done) / GUIDED.length), label: `Step ${i + 1} of ${GUIDED.length}` };
}

// Next points at the current step when it is not done, else at the next step that is not done (never backwards
// unless everything after is done).
export function guidedNext(p, cur) {
  const st = guidedState(p);
  const i = Math.max(0, GUIDED.findIndex((g) => g.id === cur));
  if (!st[GUIDED[i].id].done) return { step: GUIDED[i].id, label: GUIDED[i].label, current: true };
  for (let k = i + 1; k < GUIDED.length; k++) if (!st[GUIDED[k].id].done) return { step: GUIDED[k].id, label: GUIDED[k].label, current: false };
  const back = GUIDED.find((g) => !st[g.id].done);
  return back ? { step: back.id, label: back.label, current: false } : null;
}
