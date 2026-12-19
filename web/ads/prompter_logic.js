// AI Director Studio: the Prompter's pure helpers (no page, no network), so they can be tested with node --test.
import { sourceLine, leadLine } from "./editshot_logic.js";

// What the Prompter's drawer opens on (plan section 25, step 5b): Library pictures only. A shot's clip and still are
// written in one place, Edit the shot (Change the words on their cards).
export const prompterKinds = () => ["picture"];

// A prompt as words, with each line break kept as its own token.
export function words(text) {
  return String(text || "").match(/\n+|[^\s]+/g) || [];
}

// Compare two prompts word by word. -> { left: [{t, same}], right: [{t, same}], added, removed }
// `left` is the prompt before (words that are gone are not `same`); `right` is the refined one (new words are not `same`).
export function wordDiff(before, after, cap = 1800) {
  const A = words(before), B = words(after);
  if (A.length > cap || B.length > cap) {  // too long to compare word by word: show both plainly
    return { left: A.map((t) => ({ t, same: true })), right: B.map((t) => ({ t, same: true })), added: 0, removed: 0, tooLong: true };
  }
  const n = A.length, m = B.length, W = m + 1;
  const dp = new Uint16Array((n + 1) * W);  // dp[i][j] = longest common run of A[i..] and B[j..]
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) dp[i * W + j] = A[i] === B[j] ? dp[(i + 1) * W + j + 1] + 1 : Math.max(dp[(i + 1) * W + j], dp[i * W + j + 1]);
  }
  const left = [], right = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (A[i] === B[j]) { left.push({ t: A[i++], same: true }); right.push({ t: B[j++], same: true }); }
    else if (dp[(i + 1) * W + j] >= dp[i * W + j + 1]) left.push({ t: A[i++], same: false });
    else right.push({ t: B[j++], same: false });
  }
  while (i < n) left.push({ t: A[i++], same: false });
  while (j < m) right.push({ t: B[j++], same: false });
  return { left, right, added: right.filter((x) => !x.same && x.t.trim()).length, removed: left.filter((x) => !x.same && x.t.trim()).length };
}

// The style in force for a shot: its own choice, else the film's. -> { slug, variant, from: "own" | "film" | "" }
export function styleInForce(own, film) {
  if (own && own.slug) return { slug: own.slug, variant: own.variant || "", from: "own" };
  if (film && film.slug) return { slug: film.slug, variant: film.variant || "", from: "film" };
  return { slug: "", variant: "", from: "" };
}

// ---- what the Prompter holds for a target until it is kept: the wording you changed, and an answer not accepted yet.
// The drawer shows one target at a time; closing it, or opening it on another shot, must not lose either.

// One key per project and target: a shot's clip, a shot's still, or an item's picture by recipe.
export const targetKey = (project, t) => `${project || ""}|${t.kind}:${t.id}:${t.recipe || ""}`;

// What a state holds that is not kept yet. -> { wording, answer, busy, any }
export function unkept(st) {
  if (!st) return { wording: false, answer: false, busy: false, any: false };
  const now = String(st.text || "").trim(), acc = st.info && st.info.accepted;
  const isAcc = !!acc && !acc.stale && now === String(acc.text || "").trim();
  const wording = !!st.info && !!now && !isAcc && now !== String(st.built || "").trim();
  const answer = !!st.result, busy = !!st.busy;
  return { wording, answer, busy, any: wording || answer || busy };
}

// Whether a state held for a target is opened again: only when something in it is not kept yet, and the prompt
// the app builds is still the one it was written against (a changed plan makes the old wording stale).
export function reusable(held, built) {
  return !!held && unkept(held).any && String(held.built || "").trim() === String(built || "").trim();
}

// What is said when the drawer leaves a target with something not kept. "" when there is nothing to say.
export function heldWord(title, st) {
  const u = unkept(st);
  if (u.busy) return `${title}: the answer is still being written. It is held for you: open the Prompter there again to see it.`;
  if (u.answer) return `${title}: the answer you did not accept is held. Open the Prompter there again to see it.`;
  if (u.wording) return `${title}: the wording you changed is held, not kept. Open the Prompter there again to go on.`;
  return "";
}

// The line over a held answer when its Prompter opens again: when it came. `at` is a time in milliseconds.
export function answerWord(at, now) {
  if (!at) return "";
  const d = new Date(at), hh = String(d.getHours()).padStart(2, "0"), mm = String(d.getMinutes()).padStart(2, "0");
  const mins = Math.max(0, Math.round(((now || at) - at) / 60000));
  return `This answer came at ${hh}:${mm}${mins >= 1 ? ` (${mins} min ago)` : ""} and is not kept yet. Accept it, or ask again.`;
}

// Where a prompt on a run card comes from, in the words shown under it.
export function sourceWord(accepted, text, built) {
  const now = String(text || "").trim();
  if (accepted && !accepted.stale && now === String(accepted.text || "").trim()) return "Accepted in the Prompter. The engine gets this wording.";
  if (now === String(built || "").trim()) return "Built by the app. You can change the wording here.";
  return "Edited by you. The engine gets this wording.";
}

// The line under "The prompt now" for a shot's clip or still (Phase 1): the words in force say the same line as the run
// card and Edit the shot (sourceLine); wording in the box that is not in force says so, and what is.
// `f`: the server's in_force answer; `acc`: the accepted prompt (with its label); `built`: the built prompt.
export function drawerLine(f, text, acc, built) {
  const now = String(text || "").trim();
  if (f && now === String(f.text || "").trim()) return sourceLine(f);
  if (acc && now === String(acc.text || "").trim()) {
    const label = acc.label ? ` (${acc.label})` : "";
    if (acc.stale) return `The prompt accepted here${label}, written for an earlier version of this shot: it is not used. In use now: ${f ? leadLine(f) : "the built prompt."}`;
    return `Accepted here${label}. ${f ? "Not in use now: " + sourceLine(f) : "The Make button uses it."}`;
  }
  if (now === String(built || "").trim()) return f ? `Built by the app. Not in use now: ${sourceLine(f)}` : "Built by the app. The Make button uses it.";
  return "Changed by you, not kept yet.";
}

// Is Keep this wording offered for the wording in the box? Not for the words in force, the built prompt, the accepted
// prompt, or an accepted prompt that is out of date: keeping that one again would carry words written for an earlier
// version of the shot (old spoken lines, an old respect line) into the shot as it is now, with one press.
export function keepOffered(f, text, acc, built) {
  const now = String(text || "").trim();
  if (now === String(built || "").trim()) return false;
  if (f && now === String(f.text || "").trim()) return false;
  if (acc && now === String(acc.text || "").trim()) return false;
  return true;
}

// After Save the shot, the drawer reads the shot again. The box shows the words in force now when it held words the
// drawer had put there (the built prompt, the words in force, the accepted prompt); wording you changed stays.
export function boxUntouched(text, built, f, acc) {
  const was = String(text || "").trim();
  return [built, f && f.text, acc && acc.text].some((x) => x != null && String(x).trim() === was);
}

// The drawer's note when the style chosen now is not the style the accepted prompt was written in (P7, F8). The accepted
// prompt is not changed by choosing a style. "" when there is nothing to say. `nameOf(slug)`: a style's name.
export function styleNote(acc, slugNow, nameOf) {
  if (!acc || acc.stale || !acc.style || !slugNow || acc.style === slugNow) return "";
  const was = (nameOf && nameOf(acc.style)) || acc.style, now = (nameOf && nameOf(slugNow)) || slugNow;
  return `The prompt accepted here was written in ${was}; ${now} is chosen now. Choosing a style does not rewrite the accepted prompt: Refine in the style writes it in ${now}.`;
}

// The earlier prompts the drawer lists, newest first (Phase 2, step 2): none is trimmed away any more, so the drawer shows
// the newest `max` and Show older shows the rest. -> { shown, older: how many more Show older would show, back: whether
// Show the newest 20 is offered (the older ones are shown) }.
export const HISTORY_SHOWN = 20;
export function historyShown(history, showOlder, max = HISTORY_SHOWN) {
  const all = Array.isArray(history) ? history : [];
  const shown = showOlder ? all : all.slice(0, max);
  return { shown, older: all.length - shown.length, back: !!showOlder && all.length > max };
}

// The earlier prompts Undo can go back to: one taken out by Undo is kept, marked `undone` (prompter.undo), and is not a
// step back. And the word an undone one is listed with.
export const undoSteps = (history) => (Array.isArray(history) ? history : []).filter((x) => x && !x.undone).length;
export const historyWord = (x) => (x && x.undone ? " · taken out by Undo" : "");
// The line over the drawer's earlier prompts, accepted or not (the page review of the section 25 fixes, 1): the list is
// drawn while any are kept, and an undone one is said to be kept for the record, since nothing here uses it again. A
// clip's or still's wording by hand is offered back in Edit the shot (prompter.undone_by_hand).
export function earlierLine(history, kind, accepted) {
  const all = Array.isArray(history) ? history : [];
  const n = all.length;
  if (!n) return accepted ? "This is the first prompt accepted here." : "Nothing accepted yet. The built prompt is in use.";
  const undone = all.filter((x) => x && x.undone);
  return [accepted ? "" : "Nothing accepted now. The built prompt is in use.", `${n} earlier prompt${n === 1 ? "" : "s"} kept for this ${kind}.`,
    undone.length ? "A prompt taken out by Undo is kept for the record: Undo does not go back to it." : "",
    undone.some((x) => x.source === "hand") && (kind === "clip" || kind === "still") ? "Your wording written by hand is offered back in Edit the shot, Write the prompt by hand." : ""]
    .filter(Boolean).join(" ");
}

// ---- a paid request names the AI whose price the page showed. The server refuses a press made on another price.

// What Refine sends as `ai`: the cloud model whose cost is under the buttons, or "local" (free).
export const aiShown = (cloud) => (cloud && cloud.model ? String(cloud.model) : "local");

// A refine the server refused because another AI is chosen now (409, with the AI that is chosen: `cloud`, or null for
// the local one). -> { cloud } so the page can draw the price line again, or null for any other error.
export function staleAi(err) {
  const more = err && err.status === 409 ? err.more : null;
  return more && Object.prototype.hasOwnProperty.call(more, "cloud") ? { cloud: more.cloud || null } : null;
}

// ---- the two forms a clip's prompt is written in (ads/prompter.py FORMS). The handbook's tick chooses the one Refine in
// the style writes: ticked, MiniMax H3's fields; not ticked, plain paragraphs. A clip that has one form only keeps it.
export const FORM_WORD = { fields: "in MiniMax H3's fields", plain: "in plain paragraphs" };
const FIELD_NAME = /^(?:subject_definitions|summary|retention_analysis|detailed_description|integrated_multimodal_description|overall_soundscape|non_diegetic_music):/m;

// The form a prompt is in: "fields" when it has MiniMax H3's field names, else "plain" (prompter.form_of).
export const formOf = (text) => (FIELD_NAME.test(String(text || "")) ? "fields" : "plain");

// The words of a form, for a heading or a line ("in plain paragraphs"); "" for none.
export const formWord = (form) => FORM_WORD[form] || "";

// The form the tick starts at for this clip (the server's form_default): the film's setting for a reference clip.
export const formDefault = (info) => (info && info.form_default === "plain" ? "plain" : "fields");

// Where the tick starts when the Prompter opens on a clip: at the form of the wording in the box when the clip has it
// (an accepted prompt in MiniMax H3's fields on a film set to plain paragraphs shows ticked), else at the film's setting.
// A clip with one form only starts ticked: its form is fixed, and the tick only adds the handbook.
export function tickStart(info, text) {
  const forms = (info && Array.isArray(info.forms)) ? info.forms : [];
  if (forms.length === 1) return true;
  const f = formOf(text);
  return forms.includes(f) ? f === "fields" : formDefault(info) === "fields";
}

// The line under the tick. `kind`: the server's form_kind ("reference", "opening", "first_frame", "carry").
// `why`: why there is no copy of the Promptor to read the handbook from ("" when there is one): then the line names no
// handbook words, and for a clip with one form says the tick changes nothing.
export function tickLine(kind, ticked, why) {
  const add = why ? "The tick changes nothing for this clip." : "The tick only adds the handbook.";
  const line = kind === "reference"
    ? (ticked ? "Refine in the style writes MiniMax H3's fields, in MiniMax's order" + (why ? "." : ", with the handbook's staging and camera words.")
      : "Refine in the style writes plain paragraphs in a director's order, without the handbook.")
    : kind === "opening" ? `This clip opens on a frame, and the Studio writes it in plain paragraphs only. ${add}`
    : `This clip is written in MiniMax H3's fields only; the Studio has no plain form for it. ${add}`;
  return why ? `${line} ${why}` : line;
}

// The look an AI pass writes a shot's words for: the film's, the one every built prompt states (plan section 25, step 3:
// one look per film until Phase 3). `look` is the server's prompter.film_look: {name, words, note}.
export function lookLine(look, who = "The AI") {
  if (!look) return "";
  const w = String(look.words || "").trim();
  // Refine these words is told to leave the look to the app; Direct keeps the look the wording carries (review of step 3)
  if (!w) return `The film has no look words yet (Story, Look and places), so ${who === "Direct" ? "Direct keeps the look the wording already has" : "the AI leaves the look to the app"}.`;
  const short = w.length > 90 ? w.slice(0, 90).replace(/[\s,:;]+\S*$/, "") + "..." : w;
  return `${who} writes for the film's look, ${look.name || `"${short}"`}: the look every prompt states (Story, Look and places).`;
}

// The drawer's Refine in the style still writes in the style picked there (step 5 makes it Refine in the film's look):
// on a shot's clip or still, said when that style is not the film's look. `look`: the server's film_look, null for a
// Library picture.
export function refineLookLine(style, variant, look) {
  if (!style || !look || style.slug === look.style) return "";
  return `Refine in the style writes in ${style.name}${variant && variant.name ? ", " + variant.name : ""}, not in the film's look.`;
}

// The style an answer is accepted with: a directed answer on a shot keeps the film's look it was written for
// (`directed`: {style, variant} from the answer); anything else keeps the drawer's style.
export function acceptStyle(directed, slug, variant) {
  return directed ? { style: directed.style || "", variant: directed.variant || "" } : { style: slug, variant };
}
