// The craft notes and help lines (plan section 25, step 4). The notes are the server's (ads/continuity.py, through lint
// and Edit the shot's preview): advice with its fix, never a block. Each can be quieted for one shot, Not for this shot.
// Pure: no page in here.
import { lengthHelp } from "./page_logic.js";

export const CAMERA_HELP = "One move for the whole clip; a second move is a second shot.";
export const LENGTH_HELP = "H3 fills the time: too long for the action comes out slow.";
export const WHO_HELP = "Someone who enters later is drawn from words only.";
export const NOT_FOR = "Not for this shot";
export const SAY_AGAIN = "Say it again";
// Under the band's title: a press on a note is kept at once, unlike the rest of Edit the shot, which waits for Save.
export const BAND_LINE = "Advice from the craft of directing, read from the fields as typed. A note never stops a run. Not for this shot is kept at once and changes no prompt.";

// Each note in a few words, for the line that says which notes are quiet for this shot.
export const QUIET_WORD = {
  opens_close: "the scene opens close",
  two_moves: "two moves in one clip",
  enters: "someone comes in after the first frame",
  all_close: "every cut of the scene is close",
  one_speed: "the scene runs at one pace",
  screen_direction: "a turn back across the cut",
  no_subject: "a cut about nobody by name",
  no_purpose: "no purpose said for this shot",
};
// The notes about a whole scene, said on its first shot (ads/continuity.py).
const SCENE_NOTES = ["opens_close", "all_close", "one_speed"];

// Length's help line: how long a clip can be, then the craft.
export const lengthWords = (join, first) => `${lengthHelp(join, first)} ${LENGTH_HELP}`;

// The craft notes among the film's checks (lint) for one shot.
export const craftOf = (warnings, shotId) => (warnings || []).filter((w) => w && w.craft && w.shot === shotId);

// The line for one note that is quiet for this shot.
export const quietWord = (rule) => QUIET_WORD[rule] || String(rule).replace(/_/g, " ");
export const quietLine = (rule) => `Quiet for this shot: ${quietWord(rule)}.`;

// Not for this shot's title: a note about the scene lives on its first shot, so the press quiets it for the scene.
export const notForTitle = (rule) => (SCENE_NOTES.includes(rule)
  ? "Stop saying this note here. It is about the scene and is said on this shot. It changes no prompt."
  : "Stop saying this note for this shot. It changes no prompt.");

// Who is in it's help line, for a clip that starts on its still only: a clip from reference pictures is given each
// person's picture, and a carried clip starts on the clip before (the enters note is silent for both).
// `starts`: what the server says the shot's clip starts from (api.states starts).
export const whoHelp = (sh, starts) => (((sh && sh.join) || "cut") === "cut" && (starts === undefined || starts === "still") ? WHO_HELP : "");

// Story's flag for a shot: the alert sign for a warning, a dot when everything is advice (as the inspector marks them).
export const flagIcon = (ws) => (!(ws || []).length ? "" : ws.some((w) => w.level !== "info") ? "alert" : "dot");
