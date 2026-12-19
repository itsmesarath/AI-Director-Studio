// The run watcher's rules, with no page in them (tested with node --test).
// Nothing here sends, starts or retries a run: it only reads two lists and says what changed.
import { effectsWord } from "./look_logic.js";

const out = (r) => r.status === "queued" || r.status === "running";
const going = (job) => !!job && job.status === "running";

// What changed between two reads of the run list. Runs are compared by id, so it does not matter who collected a
// finished run: this page, Make all's own line on the server, or another tab.
//   before  the runs the page knew; null on the first read after a project opens (nothing is news then)
//   after   the runs the server reports now
// -> { arrived: runs that finished with a result, failed: runs that failed, started: runs that are out now and were not,
//      changed: whether anything differs at all }
export function runChanges(before, after) {
  const first = before == null, was = new Map((before || []).map((r) => [r.id, r]));
  const arrived = [], failed = [], started = [];
  let changed = !first && (after || []).length !== was.size;
  for (const r of after || []) {
    const old = was.get(r.id);
    if (!first && (!old || old.status !== r.status)) changed = true;
    if (out(r)) { if (!first && !(old && out(old))) started.push(r); continue; }
    // news only if the page saw it out, or never saw it at all (started and finished between two reads)
    if (first || (old && !out(old))) continue;
    if (r.status === "done" && r.result) arrived.push(r);
    else if (r.status === "failed") failed.push(r);
  }
  return { arrived, failed, started, changed };
}

// What a finished run brought, in the shape the page marks as fresh: a still, a take or a layout of a shot, or a picture
// of an item. A layout belongs to its shot (Draw the layout), never to the Library.
export function arrivalOf(run) {
  const t = run.target || {}, res = run.result || {};
  if (t.kind === "rain") return { kind: "clip", shot: res.shot || t.id, n: res.n };  // rain lands as a new take of its shot
  if (t.kind === "still" || t.kind === "clip" || t.kind === "layout") return { kind: t.kind, shot: res.shot || t.id, n: res.n };
  // Views of this place: the first new view (an item in the place's folder), how many came, and the place
  if (t.kind === "views") return { item: res.item || t.id, n: res.n, views: res.count || 1, place: t.id };
  return { item: res.item || t.id, n: res.n };
}

// How many views a Views of this place run brought: "4 draft views".
export const viewsWord = (n) => `${n || 0} draft view${n === 1 ? "" : "s"}`;

// What a run is called in the run list, the header and a failure note. `names`: the film's names, by id.
export function runLabel(run, names) {
  const t = (run && run.target) || {};
  if (t.kind === "still") return `Still for ${t.id}`;
  if (t.kind === "clip") return `Clip ${t.id}`;
  if (t.kind === "layout") return `Layout for ${t.id}`;
  // a Weather and light run keeps the kind "rain" (rainrun.py): its record's `what` and `effects` name its light, "Blue hour on S02"
  if (t.kind === "rain") return run.what === "weather" ? `${effectsWord(run.effects)} on ${t.id}` : `Rain on ${t.id}`;
  if (t.kind === "views") return `Views of ${(names || {})[t.id] || t.id}`;
  return (names || {})[t.id] || "A picture";
}

// Whether the watcher goes on: a run is out, or a line (Make all) or a job (Direct every shot) is still working.
// Between two pictures of a line no run is out for a moment; the watcher must not stop there.
// `planning`: a paid plan is being written and this page is not the one waiting for its answer (it was opened again).
export function keepWatching(runs, making, directing, planning) {
  return (runs || []).some(out) || going(making) || going(directing) || !!planning;
}

// What is said when a run failed. The server gives the reason (out of memory, lost by ComfyUI, stopped); it is said
// as it is. Without one, the fixed sentence. The page never starts the run again.
export function failedWord(label, run) {
  const why = String((run && run.error) || "").trim();
  return why ? `${label}: ${why}` : `${label} failed. Nothing was retried.`;
}

// A request that got no answer at all (the server is stopped, or the network is gone), in plain words.
export function noAnswer(embedded) {
  return embedded ? "The Studio's server did not answer. Is ComfyUI still running?" : "The Studio's server did not answer. Is it still running?";
}
export function friendly(error, embedded) {
  const text = String((error && error.message) || error || "");
  if ((error && error.name === "TypeError") || /failed to fetch|networkerror|load failed|network request failed/i.test(text)) return noAnswer(embedded);
  return text || "Something went wrong";
}

// Reads that fail in a row. Three, and the page says the server is not answering; one success clears it.
export const SILENT_AFTER = 3;
export const tally = (n, ok) => (ok ? 0 : (n || 0) + 1);
export const silent = (n) => (n || 0) >= SILENT_AFTER;
export const SILENT_WORD = "The Studio's server is not answering. Runs are not lost: what is being made goes on, and this page catches up when the server answers again.";

// Notes at the foot of the page. One that reports a fault, or carries a button, stays until it is dismissed.
export const TOAST_MAX = 4;
export const toastStays = (kind, action) => kind === "bad" || !!action;
