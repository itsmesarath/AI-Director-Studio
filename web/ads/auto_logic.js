// Plan with AI, Direct every shot and Make all: the wording and the sums, with no page in them (tested with node --test).
import { money } from "./settings_logic.js";

const n = (x) => Number(x || 0).toLocaleString("en-US");
const plural = (k, one, many) => `${k} ${k === 1 ? one : many || one + "s"}`;

// The rows of a cost card: [[label, text], ...]. `card` has model, provider_name, tokens_in, tokens_out, price, cost.
export function costRows(card, name) {
  if (card.provider === "local") return [["Written by", card.model], ["Runs on", "This computer · Ollama"], ["API credits", "None"]];
  return [["Written by", `${name || card.model} (${card.provider_name})`], ["Goes in", `about ${n(card.tokens_in)} tokens`], ["Comes back", `about ${n(card.tokens_out)} tokens, the model's thinking included (a guess: it can be more)`],
    ["Costs", card.cost == null ? "not known: type this model's price in Settings to see it" : `about ${money(card.cost)}${card.price && card.price.from ? ` (${card.price.from})` : ""}`]];
}

// The rows of Direct every shot's cost card: the same, and the most the line can cost. The server starts the line with
// that figure as its limit, and the line stops by itself when it has spent it.
export function directRows(card, name) {
  const rows = costRows(card, name);
  if (card.provider !== "local" && card.at_most != null) rows.push(["At most", `${money(card.at_most)}: the line stops by itself when it has spent this`]);
  return rows;
}

// Plan section 25, step 6 (decision 2): what Direct every shot leaves, said on its card and when the line is done.
export const DIRECT_WAIT = "The words wait in each shot's Edit the shot. Nothing is used until you put them in.";

const listed = (ids) => `${ids.slice(0, 4).join(", ")}${ids.length > 4 ? " and more" : ""}`;
// nothing left to send (page review N5): every reason a shot is left alone, said
export const NOTHING_LEFT = "Nothing to direct now: every shot that can be directed already has its words, waiting in Edit the shot, put in, or chosen by you.";

// What Direct every shot would do, in one sentence: one request a shot (the still is made from the same words), and the
// shots that have no words to direct yet. `card.shots` (an older server: `prompts`), `card.no_words`; `card.names`, the
// shots it would send, and `card.again`, those directed before for an earlier version of the shot (page review I1: a
// second charge for a shot is named, never hidden in a number).
export function directSummary(card) {
  const n = Number(card.shots ?? card.prompts ?? 0), none = card.no_words || [], names = card.names || [], again = card.again || [];
  const empty = none.length ? ` ${plural(none.length, "shot")} ${none.length === 1 ? "has" : "have"} no words to direct yet (${listed(none)}): write what happens first.` : "";
  if (!n) return `${NOTHING_LEFT}${empty}`;
  const before = again.length ? ` ${listed(again)} ${again.length === 1 ? "was" : "were"} directed before, for an earlier version of the shot, so ${again.length === 1 ? "it is" : "they are"} asked again.` : "";
  return `${plural(n, "shot")} to direct${names.length ? ` (${listed(names)})` : ""}, one request each: the still is made from the same words.${before}${empty}`;
}

// Where a directing job stands.
export function directWord(job) {
  if (!job) return "";
  if (job.fallback_at) return `Switched to local ${job.model} at ${job.fallback_at} after the cloud quota ran out. ` + directWord({...job,fallback_at:null});
  const spent = job.cost || job.unknown ? ` ${job.status === "running" ? `About ${money(job.cost)} so far` : `It cost about ${money(job.cost)}`}${job.unknown ? `, and ${plural(job.unknown, "request")} with no known price` : ""}.` : "";
  const out = job.skipped || [];
  const skipped = out.length ? ` ${plural(out.length, "shot")} ${out.length === 1 ? "was" : "were"} left out (${listed(out.map((s) => s.shot))}); each says why.` : "";
  const stopAt = job.limit != null && !job.stopping ? ` It stops by itself at ${money(job.limit)}.` : "";
  if (job.status === "running") return `${job.model} is directing ${job.current}: ${job.done} of ${job.total} done.${spent}${stopAt}${job.stopping ? " Stopping after this one." : ""}${skipped}`;
  if (job.status === "done") return `Done: ${plural(job.done, "shot")} directed. ${DIRECT_WAIT}${spent}${skipped}`;
  // a line that reached its spending limit says so itself (`why`), with what to do next
  if (job.status === "stopped" && job.why) return `Stopped: ${job.done} of ${job.total} done. ${job.why}${skipped}`;
  if (job.status === "stopped") return `Stopped: ${job.done} of ${job.total} done. Press Direct again to go on from here.${spent}${skipped}`;
  return `Stopped on an error after ${job.done} of ${job.total}: ${job.error} Nothing was tried again.${spent}${skipped}`;
}

// What Make all would do: the ready ones, the waiting ones, the minutes.
export function makeAllSummary(list) {
  const ready = list.filter((r) => r.ready), waiting = list.filter((r) => !r.ready);
  const known = ready.filter((r) => r.minutes != null), minutes = known.reduce((a, r) => a + Number(r.minutes), 0);
  const mins = Math.max(1, Math.round(minutes)), word = plural(mins, "minute");
  const time = !ready.length ? "" : known.length === ready.length ? `, about ${word}` : known.length ? `, more than ${word}` : "";
  return { ready, waiting, text: ready.length ? `${plural(ready.length, "picture")}${ready.length > 1 ? ", one after another" : ""}${time}. ${ready.length > 1 ? "Each" : "It"} arrives as a draft for you to approve. A picture that fails stops the line, and nothing is tried again.`
    : (waiting.length ? "No picture can be made right now. Each one below says what it waits for." : "Every Library item has a picture already.") };
}

export const STATE_WORD = { waiting: "Waiting", making: "Being made", made: "Made", failed: "Failed" };

// A three-view sheet's row on Make all's list (ads/makeall.py SHEET_ROW), and why such rows are there at all.
export const isSheetRow = (r) => String((r && r.id) || "").startsWith("sheet:");
export const SHEETS_WHY = "Three-view sheets are listed because of the film setting in Story, The look, the places and the light. Untick it there to make a sheet only when you press for one.";

// Where the line stands.
export function lineWord(line) {
  if (!line) return "";
  const made = line.items.filter((i) => i.state === "made").length, of = line.items.length;
  if (line.status === "running") return `Making ${line.items[line.i].name}: ${made} of ${of} made.${line.stopping ? " Stopping after this one." : ""}`;
  if (line.status === "done") return `Done: ${plural(made, "picture")} made. ${made === 1 ? "It is a draft: open it and approve it." : "They are drafts: open each one and approve it."}`;
  if (line.status === "stopped") return `Stopped: ${made} of ${of} made.`;
  return `Stopped on an error after ${made} of ${of}. ${line.error}`;
}

// The label of the Library's button.
export function makeAllLabel(line) {
  return line && line.status === "running" ? `Making ${line.items.filter((i) => i.state === "made").length + 1} of ${line.items.length}` : "Make all";
}

// Which shot a directing job is on: the done and the left-out ones are behind it.
const directAt = (job) => Math.min(Number(job.total) || 0, (Number(job.done) || 0) + (job.skipped || []).length + 1);

// The label of Story's button: while a job runs it says where the job stands and what it has cost so far,
// so paid requests are never out of sight after the dialog is closed.
export function directLabel(job) {
  if (!job || job.status !== "running") return "Direct every shot";
  const cost = job.cost ? ` · about ${money(job.cost)}` : "";
  return `${job.stopping ? "Stopping after" : "Directing"} ${directAt(job)} of ${job.total}${cost}`;
}

// The header's run chip when no engine run is out but a job or a line is working. "" when neither is.
export function jobChip(directing, making) {
  if (directing && directing.status === "running") return `${directing.stopping ? "Stopping after" : "Directing"} ${directAt(directing)} of ${directing.total}`;
  if (making && making.status === "running") return makeAllLabel(making);
  return "";
}

// ---- a plan the AI was paid to write. The server keeps it in the project's folder until it is used or thrown away.

// What the Story page says about it. `waiting` is the project's plan_waiting ({words, ...}); `planning` is true while
// a paid plan is being written. -> { text, look: whether Look at the plan and Throw it away are offered } or null
export function heldNotice(waiting, planning) {
  if (planning) return { text: "The AI is planning this film. The plan is kept in the project the moment it arrives, so it is not lost if this page is closed.", look: false };
  if (waiting && waiting.token) return { text: waiting.words || "A plan you paid for is waiting.", look: true };
  return null;
}

// What is said when a plan arrives, or does not, and no dialog is open to show it.
export function arrivedWord(waiting) {
  return waiting && waiting.token ? `${waiting.words || "A plan you paid for is waiting."} It is on the Story page until you use it or throw it away.`
    : "The plan that was being written is not waiting: the request failed, or its answer could not be used. Settings shows what was charged this month.";
}

// What is said after Throw it away. `dropped` is the server's answer: {kept_as} or null.
export function droppedWord(dropped) {
  return dropped && dropped.kept_as ? `The plan was thrown away. The AI's answer is kept in the project's folder (${dropped.kept_as}), and the Studio no longer offers it.`
    : "No plan was waiting any more.";
}

// The names ticked as people among a rule plan's guesses, as the server takes them (the same list for propose and apply).
export function tickedPeople(guessed, changes = {}) {
  return (guessed || []).filter((g) => (g.name in changes ? changes[g.name] : g.person)).map((g) => g.name);
}
// How a guess is shown beside its tick box: the name, and how the script wrote it when that differs.
export const guessLabel = (g) => (String(g.written || "").trim() && g.written !== g.name ? `${g.name} (written ${g.written})` : g.name);
