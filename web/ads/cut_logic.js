// AI Director Studio: the Cut's rules with no page in them (tested with node --test). Nothing here sends a request.

// ---------------------------------------------------------------- the timeline follows the playhead
// scrollLeft: how far the timeline is scrolled; viewWidth: how much of it shows; x: where the playhead is, in pixels
// from the timeline's start. -> the scroll to set. While the playhead is in view nothing moves. Once it is out of view
// the timeline is scrolled so that the playhead stands a fifth of the way in from the left, never further back than
// the start.
export function follow(scrollLeft, viewWidth, x) {
  const w = Number(viewWidth) || 0, at = Number(x) || 0;
  if (w <= 0 || (at >= scrollLeft && at <= scrollLeft + w)) return scrollLeft;
  return Math.max(0, Math.round(at - w / 5));
}

// Did the playhead just leave the part of the timeline that shows? `before` is where it was a moment ago. A playhead
// that was already out of view (you scrolled away to look at another part while the film plays) is left alone.
export function leftView(scrollLeft, viewWidth, before, x) {
  const w = Number(viewWidth) || 0, inside = (p) => p >= scrollLeft && p <= scrollLeft + w;
  return w > 0 && inside(Number(before) || 0) && !inside(Number(x) || 0);
}

// Where the playhead is in the timeline's own scrolling content: the measure scrollLeft counts in. The rows start a
// little inside the timeline's window (its padding), and the playhead is a share of the rows' width along them.
// rowLeft and windowLeft are the offsetLeft of the rows and of the scrolling window: both are measured from the same
// box further out, which is not the window itself (the track names stand between that box and the window, so
// rowLeft alone would put the playhead hundreds of pixels too far right). windowBorder is the window's own border.
export function headAt(frame, frames, rowWidth, rowLeft, windowLeft, windowBorder) {
  const n = (v) => Number(v) || 0;
  const pad = Math.max(0, n(rowLeft) - n(windowLeft) - n(windowBorder));
  return pad + (n(frames) > 0 ? n(frame) / n(frames) : 0) * n(rowWidth);
}

// ---------------------------------------------------------------- the viewer's shape
// The shape of the viewer's frame for a film: { shape: "16 / 9", ratio: "1.7778" } for CSS, or null for a 9:16 film
// (and for a film whose shape is not written as two numbers), which the page draws as it always has.
// aspect: the film's, "16:9".
export function frameShape(aspect) {
  const m = String(aspect || "").trim().match(/^(\d+(?:\.\d+)?)\s*[:/x]\s*(\d+(?:\.\d+)?)$/i);
  const w = m ? Number(m[1]) : 0, h = m ? Number(m[2]) : 0;
  if (!(w > 0 && h > 0) || w * 16 === h * 9) return null;
  return { shape: `${w} / ${h}`, ratio: String(Math.round((w / h) * 10000) / 10000) };
}

// ---------------------------------------------------------------- reading the cut
// Is the read on its way the one wanted now? A read is of one film at one revision: {name, rev}.
export const sameRead = (a, b) => !!a && !!b && a.name === b.name && a.rev === b.rev;

// ---------------------------------------------------------------- kept clips, or the pass through the stills
// data: what GET cut answers. want: "clips" or "stills". -> { mode, el }: the list the page plays. The pass through
// the stills is there only when a shot would be shown as a still (data.with_stills); otherwise it is the kept clips.
export function listFor(want, data) {
  const ws = data && data.with_stills;
  return want === "stills" && ws && ws.clips && ws.clips.length ? { mode: "stills", el: ws } : { mode: "clips", el: (data && data.edit) || { clips: [] } };
}

// Changing between the two lists keeps the playhead on the shot it was on: the film frame that shot starts at in the
// list gone to, or 0 when the shot is not in it.
export function sameShot(from, to, at) {
  const cur = ((from && from.clips) || []).find((c) => at < c.start_f + c.frames);
  const there = cur ? ((to && to.clips) || []).find((c) => c.shot === cur.shot) : null;
  return there ? there.start_f : 0;
}

// ---------------------------------------------------------------- a still in the pass
// What is said in a shot, as captions under its still: [{ who, text }]. Spoken lines first, then the narration.
export function captions(shot) {
  const sh = shot || {}, out = [];
  for (const l of sh.lines || []) if (l && l.text) out.push({ who: (l.speaker || "") + (l.off_screen ? ", from off screen" : ""), text: `“${l.text}”` });
  for (const n of sh.narration || []) if (n) out.push({ who: "Narration", text: String(n) });
  return out;
}

// The sentence in a still's panel: which picture is held, and for how long. entry: the still's entry in the list
// (held_from: the shot the picture belongs to when it is not the shot's own; video: it is a frame of a kept clip).
export function heldWord(entry, length) {
  const e = entry || {};
  if (!e.held_from) return `This shot has no kept clip yet. Its approved still is held for the shot's planned length, ${length}, without sound.`;
  const what = e.video ? `The last frame of ${e.held_from}'s kept clip` : `${e.held_from}'s still`;
  return `This shot carries on from the shot before it and has no kept clip or still of its own. ${what} is held for the shot's planned length, ${length}, without sound.`;
}

// A still's block on the timeline, for a screen reader.
export const stillLabel = (entry) => (entry && entry.held_from ? `the picture of ${entry.held_from} held for its planned length` : "its still held for its planned length");

// ---------------------------------------------------------------- the export dialog
// What an export would hold, in one sentence. el: the list it writes; size: {width, height}; len: its length in words.
export function exportWord(el, size, len) {
  const e = el || { clips: [] }, st = (e.stills || []).length, n = e.clips.length - st, dims = `${size.width} x ${size.height}`;
  const s = (k) => (k === 1 ? "" : "s");
  if (!st) return `${n} of ${e.of} clips, ${len}, ${dims}, with every join trimmed.`;
  return `${n} kept clip${s(n)} and ${st} still${s(st)}, ${len}, ${dims}. Each still is held for its shot's planned length, without sound.`;
}

// The shots an export leaves out, in one sentence ("" when none). stills: it is an animatic.
export function leftOutWord(missing, stills) {
  const m = missing || [];
  if (!m.length) return "";
  const names = m.slice(0, 8).join(", ") + (m.length > 8 ? ` and ${m.length - 8} more` : ""), one = m.length === 1;
  return stills ? `${names} ${one ? "has" : "have"} neither a kept clip nor an approved still and ${one ? "is" : "are"} left out.`
    : `${names} ${one ? "has" : "have"} no kept clip and ${one ? "is" : "are"} left out.`;
}

// What the request to export carries: nothing but the name for the film as made (as it always was), `size` for a film
// size and `stills` for an animatic.
export function exportBody(name, size, stills) {
  const b = { name };
  if (size) b.size = [size.width, size.height];
  if (stills) b.stills = true;
  return b;
}

// One line of the Exports list.
export function exportRow(x, when, len) {
  const st = (x.stills || []).length, miss = (x.missing || []).length;
  return `${when} · ${len} · ${x.clips} clip${x.clips === 1 ? "" : "s"}${st ? ` · ${st} still${st === 1 ? "" : "s"}` : ""}${miss ? ` · ${miss} left out` : ""} · ${x.width} x ${x.height}`;
}

// ---------------------------------------------------------------- colour match (colour.plan)
// a clip's average colour against the clip its scene is matched to, in plain words
export function differs(d) {
  const lum = (d[0] + d[1] + d[2]) / 3, warm = d[0] - d[2], w = [];
  if (Math.abs(lum) >= 1.5) w.push(lum > 0 ? "brighter" : "darker");
  if (Math.abs(warm) >= 3) w.push(warm > 0 ? "warmer" : "cooler");
  return w.length ? w.join(" and ") : "almost the same";
}
// The line under Colour match for one clip: ck is colour.plan's entry, cs its scene's, shot the clip's own id. A clip graded to a time
// of day unlike the clip it is compared with is left as made for that reason, and ck.why says so (never "too small a difference").
export function colourLine(ck, cs, shot) {
  if (!ck || ck.diff == null) return "This clip could not be measured.";
  if (ck.is_ref) return cs.clips.length > 1 ? "The scene is compared with this clip. It stays as made." : "The only kept clip in this scene.";
  if (ck.why) return `Against ${ck.ref}, this clip is ${differs(ck.diff)}. ${ck.why}`;
  const pct = Math.round(cs.strength * 100);
  if (ck.chain && ck.chain !== shot) return `This clip carries on from ${ck.chain} and moves with it, so the join between them shows no colour step` + (ck.apply ? `. The viewer and the export move both ${pct}% of the way.` : ".");
  return `Against ${ck.ref}, this clip is ${differs(ck.diff)}` + (ck.apply ? `. The viewer and the export move it ${pct}% of the way.` : cs.on ? ". Too small a difference to see: left as made." : ".");
}
