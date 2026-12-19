// The why of a scene and a shot (plan section 25, step 7b; decision 9): what a scene is for, the beat where it turns, the
// colour it should hold, and why a shot is in the film. The owner's own reasons, one line each, given to Direct and to
// Plan with AI to direct by. They never go into a prompt (the server: ads/project.py, set_scene_why and edit_shot).
// Pure: no page in here.

export const WHY_HOLDS = 200;  // project.WHY_CHARS: more is refused with the box's name, never cut short
export const SCENE_KEYS = ["intent", "turn", "colour_note"];
export const WHY_LABEL = { intent: "What this scene is for", turn: "The turn", colour_note: "Colour note", purpose: "Why this shot" };
export const WHY_HELP = {
  intent: "One line: what the audience should feel or learn by the end of the scene.",
  turn: "The beat where the scene changes, in a few words. Leave it empty when it holds one note.",
  colour_note: "The colour the scene should hold, such as cool blue dusk, warming at the lamp. The colour match in the Cut shows it.",
  purpose: "One line: whether it changes the feeling, moves the action or raises the pressure.",
};
export const WHY_NEVER = "For you and for Direct. It never goes into a prompt.";
export const SCENE_NOTES = "Scene notes";
export const SCENE_NOTES_TITLE = "What this scene is for, the turn and its colour. For you and for Direct: never in a prompt.";

const one = (s) => String(s == null ? "" : s).split(/\s+/).filter(Boolean).join(" ");

// [[label, words]] for the scene's notes that are said, in order.
export const sceneRows = (sc) => SCENE_KEYS.map((k) => [WHY_LABEL[k], one(sc && sc[k])]).filter(([, t]) => t);
// The scene's notes on one line, for the Board and Edit the shot; "" when none is said.
export const sceneLine = (sc) => sceneRows(sc).map(([k, t]) => `${k}: ${t}`).join(" · ");
// A shot's purpose for Story's row and the inspector; "" when none is said.
export const purposeLine = (sh) => (one(sh && sh.purpose) ? `${WHY_LABEL.purpose}: ${one(sh.purpose)}` : "");
// What Save sends for a scene: every box, as typed (an empty box takes the word away).
export const sceneFields = (values) => Object.fromEntries(SCENE_KEYS.map((k) => [k, String((values && values[k]) || "")]));
// The toast after Save.
export const savedWord = (sceneId) => `Scene ${sceneId}'s notes are saved. No prompt changed.`;
// A craft note as Edit the shot's band says it: the no_purpose note points at the box above the band, not at the dialog
// it is already in (the page review of 2026-11-27).
export const bandText = (n) => (n && n.rule === "no_purpose" ? String(n.text).replace("(Edit the shot, Why this shot)", "(Why this shot, above)") : String((n && n.text) || ""));
// What a new plan (rules or AI) replaces: the scenes and shots there now, and the notes written for them (story.propose's
// and aiplan.to_plan's `replaces`; a plan kept before step 7b has no count and says none).
export const replacesWord = (rep) => {
  const n = Number((rep && rep.notes) || 0);
  return `Replaces the ${rep.scenes} scenes and ${rep.shots} shots there now`
    + (n ? `, and the ${n} note${n === 1 ? "" : "s"} written for them (what a scene is for, the turn, its colour, why a shot).` : ".");
};
