// AI Director Studio: the rules of the Blocking dialog, with no page in them.
// The dialog keeps the numbers that are in its boxes in a small model of its own ("working numbers": per cent, as they
// are typed), so a redraw puts them back, the preview can be drawn from them before they are saved, and closing can
// say when they would be lost. The server keeps a blocking in shares of the frame (0.3); the boxes show per cent (30).

// A share as the per cent a box shows, to one decimal.
export const pct = (v) => Math.round(Number(v) * 1000) / 10;

// What is typed in a box, as a share. An empty box or anything that is not a number is null: the server then says which
// number is missing, in the words it uses when saving is refused (an empty box used to be sent as 0).
export function share(text) {
  const t = String(text ?? "").trim(), n = Number(t);
  return t === "" || !Number.isFinite(n) ? null : Math.round(n * 10000) / 1000000;  // 73.4 is 0.734, not 0.7340000000000001
}

// The saved blocking as working numbers: {size, frame: {x, y, w} | null, boxes: {id: {x, y, h, guess}}}, each number the
// text its box shows.
export function toWorking(b) {
  const text = (v) => String(pct(v));
  return { size: b.size || "", frame: b.frame ? { x: text(b.frame[0]), y: text(b.frame[1]), w: text(b.frame[2]) } : null,
    boxes: Object.fromEntries(Object.entries(b.boxes || {}).map(([id, v]) => [id, { x: text(v.x), y: text(v.y), h: text(v.h), guess: !!v.guess }])) };
}

// Working numbers as the blocking that is saved, or tried in a preview. The frame is the film's shape, so its height
// follows its width: the server works it out, and the width is sent in its place.
export function toBlocking(w) {
  const f = w.frame;
  return { size: w.size, frame: f ? [share(f.x), share(f.y), share(f.w), share(f.w)] : null,
    boxes: Object.fromEntries(Object.entries(w.boxes).map(([id, v]) => [id, { x: share(v.x), y: share(v.y), h: share(v.h), guess: !!v.guess }])) };
}

const sameNumber = (a, b) => { const x = share(a), y = share(b); return x !== null && y !== null && Math.abs(x - y) < 1e-9; };

// Whether the working numbers are for this saved blocking at all: the same ones in the frame, and a frame on the place's
// picture or none. After the shot's blocking was proposed again or taken away somewhere else, they are not.
export function fits(w, b) {
  if (!w || !b) return false;
  const mine = Object.keys(w.boxes).sort(), theirs = Object.keys(b.boxes || {}).sort();
  return !!w.frame === !!b.frame && mine.length === theirs.length && mine.every((id, i) => id === theirs[i]);
}

// The working numbers to go on with after a redraw: the ones in hand while they fit the saved blocking, else the saved ones.
export const carryOn = (w, b) => (fits(w, b) ? w : toWorking(b));

// Whether a box holds something other than what is saved: these are the numbers a close, a new proposal or taking the
// blocking away would lose. "30" and "30.0" are the same number; an empty box is a change.
export function differs(w, b) {
  if (!w || !b) return false;
  if (!fits(w, b)) return true;
  const s = toWorking(b);
  if (w.frame && !["x", "y", "w"].every((k) => sameNumber(w.frame[k], s.frame[k]))) return true;
  return Object.keys(w.boxes).some((id) => !["x", "y", "h"].every((k) => sameNumber(w.boxes[id][k], s.boxes[id][k])));
}

// Where the preview is asked for. Without `tried` it is the saved blocking's picture. With it, the server draws these
// numbers on a copy it never saves: `b` carries them, and the request stays a GET that only reads.
export function previewUrl(name, id, tried, t) {
  const base = `/ads/api/shot/blocking_preview?name=${encodeURIComponent(name)}&id=${encodeURIComponent(id)}&t=${t}`;
  return tried ? `${base}&b=${encodeURIComponent(JSON.stringify(tried))}` : base;
}

// Previews are asked for one after another while numbers change, and an answer can arrive after a newer one was asked
// for. Each request takes a number; only the newest one's answer is shown.
export function newest() {
  let n = 0;
  return { next: () => ++n, is: (k) => k === n };
}

// One preview on its way at a time. A number box reports a change on every step of its arrows, and a held arrow key
// about thirty times a second: each one used to be a request, drawn from full-size pictures, and the server fell
// behind (another page's request waited over a second). So:
//   soon()  a number changed: ask a moment after the last change (`wait`), not on every step;
//   now()   the dialog was drawn: ask at once;
//   back()  the one that was on its way has come back, good or refused.
// While one is on its way, whatever asks is remembered as one request, and asked when that one is back: `ask` reads
// the numbers then, so it is drawn from the newest ones. A request that never comes back (`lost` ms) no longer holds
// the next one up. stop() ends the waiting (the dialog was closed).
export const PREVIEW_WAIT_MS = 150;
export function oneAtATime(ask, { wait = PREVIEW_WAIT_MS, lost = 10000, timers = globalThis } = {}) {
  let out = false, again = false, waiting = null, gone = null;
  const back = () => {
    timers.clearTimeout(gone); gone = null;
    if (!out) return;
    out = false;
    if (again) { again = false; go(); }
  };
  const go = () => {
    timers.clearTimeout(waiting); waiting = null;
    if (out) { again = true; return; }
    out = true;
    gone = timers.setTimeout(back, lost);
    ask();
  };
  return {
    soon: () => { timers.clearTimeout(waiting); waiting = timers.setTimeout(go, wait); },
    now: go, back,
    stop: () => { timers.clearTimeout(waiting); timers.clearTimeout(gone); waiting = gone = null; again = false; out = false; },
    out: () => out,
  };
}

// What a preview is drawn from: the saved blocking, or the numbers in the boxes. Two that are the same need no new picture.
export const drawnFrom = (w, b) => (differs(w, b) ? "tried " + JSON.stringify(toBlocking(w)) : "saved " + JSON.stringify(b));

// What the line under the preview says: what it shows, and when it is drawn again. A number box reports a change when
// it is left, on Enter, and on each step of its arrows; the preview follows a moment after the last of those.
const AGAIN = "it is drawn again a moment after you leave a box, press Enter or step a number with the arrows.";
export const previewWord = (changed) => (changed
  ? `The preview shows the numbers in the boxes. They are not saved yet. After a change ${AGAIN}`
  : `The preview shows the saved blocking. Change a number and ${AGAIN}`);

// The question before something that would lose numbers that are not saved, and the button that goes on with it.
export const LOSES = {
  close: { text: "The numbers you changed are not saved. Closing now loses them.", yes: "Close without saving" },
  propose: { text: "Proposing again replaces every number here, the ones you changed and have not saved too.", yes: "Propose again" },
  remove: { text: "Removing the blocking takes every number here away, the ones you changed and have not saved too. The still is then made from a description in words.", yes: "Remove the blocking" },
};
