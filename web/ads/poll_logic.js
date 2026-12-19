// How often the page reads the run list while something is out, with no page in it (tested with node --test).
// A clip takes three to six minutes. Read every 1.2 s, that is about 250 reads while memory is at its limit, so the
// page reads quickly only while there is news to expect: the first moments of a run, and just after anything changed.
// Nothing here sends, starts or retries a run.

export const FAST_MS = 1200;   // the first seconds of a run, and the seconds after a change
export const SLOW_MS = 4000;   // a run that is working and has said nothing new for a while
export const FRESH_MS = 10000; // how long "the first seconds" and "just after a change" last

// msSinceStart: since the watcher started (or a press started a run); msSinceLastChange: since a per cent or a state changed.
// -> the wait before the next read, in ms
export function pollEvery(msSinceStart, msSinceLastChange) {
  return Number(msSinceStart) < FRESH_MS || Number(msSinceLastChange) < FRESH_MS ? FAST_MS : SLOW_MS;
}

// What the page compares between two reads: each run's state and its per cent. A change in either is news.
export function runSignature(runs, live) {
  const pct = live || {};
  return (runs || []).map((r) => `${r.id}:${r.status}:${pct[r.id] == null ? "" : pct[r.id]}`).join("|");
}
