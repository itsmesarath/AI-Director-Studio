// AI Director Studio: review with the craft's eyes (plan section 25, step 8). Pure: no page, no request.
// The Look for list and the score sheet are digest D4 (ads/craft_digest/review.md), handed to the page by GET review/craft
// (ads/scoresheet.page): page text for a person, sent to no model. A score changes no take, still or clip.
import { whenWord } from "./page_logic.js";

export const ADVICE = "A score is advice: a person decides.";

// A score is a whole number from 1 to 5; anything else is no score.
const scoreOf = (v) => (Number.isInteger(v) && v >= 1 && v <= 5 ? v : null);

// The two weakest lines of the scores given: the lowest first, ties in the sheet's order.
export function weakest(lines, scores, n = 2) {
  return (lines || []).map((l, i) => ({ id: l.id, i, v: scoreOf((scores || {})[l.id]) })).filter((x) => x.v != null)
    .sort((a, b) => a.v - b.v || a.i - b.i).slice(0, n).map((x) => x.id);
}

// The skill's pass rule, read from the sheet: no line below `floor`, and the `higher` lines at their own mark.
// -> { scored, done (every line scored), passes (null until done), under (ids below the floor), short (ids below their higher mark), weakest }
export function verdict(sheet, scores) {
  const lines = (sheet && sheet.lines) || [], rule = (sheet && sheet.pass) || { floor: 3, higher: {} };
  const got = lines.filter((l) => scoreOf((scores || {})[l.id]) != null);
  const done = lines.length > 0 && got.length === lines.length;
  const under = got.filter((l) => scores[l.id] < rule.floor).map((l) => l.id);
  const short = got.filter((l) => rule.higher[l.id] && scores[l.id] < rule.higher[l.id]).map((l) => l.id);
  return { scored: got.length, done, passes: done ? !under.length && !short.length : null, under, short, weakest: weakest(lines, scores) };
}

const areaOf = (sheet, id) => ((sheet.lines || []).find((l) => l.id === id) || { area: id }).area;
const listed = (xs) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : xs[0] || "");

// The verdict in words. Advice: it never keeps, rejects or makes anything.
export function verdictWords(sheet, v) {
  if (!v.done) return `${v.scored} of ${(sheet.lines || []).length} lines scored.`;
  if (v.passes) return "Passes the skill's rule.";
  const under = v.under.map((id) => areaOf(sheet, id)), short = v.short.filter((id) => !v.under.includes(id)).map((id) => areaOf(sheet, id));
  const parts = [under.length ? `${listed(under)} ${under.length > 1 ? "are" : "is"} under ${sheet.pass.floor}` : "",
    short.length ? `${listed(short)} ${short.length > 1 ? "need" : "needs"} ${Math.max(...v.short.map((id) => sheet.pass.higher[id]))} or above` : ""].filter(Boolean);
  return `Below the skill's rule: ${parts.join("; ")}.`;
}

// What a score looks like: the skill's words at 1, 3 and 5; 2 and 4 sit between them.
export function anchorWords(line, n) {
  const at = (line && line.at) || {};
  if (n === 2) return `Between 1 and 3. At 3: ${at["3"]}`;
  if (n === 4) return `Between 3 and 5. At 5: ${at["5"]}`;
  return at[String(n)] || "Not scored yet.";
}

// What Keep this sheet sends: the scores, each fix that says something (one line, tidied), the note. `shown`: the lines
// whose fix boxes are on screen (the two weakest); a fix typed for a line that has since left the screen is not sent,
// so the sheet kept is the sheet seen.
export function sheetBody(name, scene, scores, fixes, note, shown) {
  const said = (x) => String(x || "").split(/\s+/).filter(Boolean).join(" ");
  const on = (k) => (Array.isArray(shown) ? shown.includes(k) : k in (scores || {}));
  const fx = Object.fromEntries(Object.entries(fixes || {}).filter(([k]) => on(k)).map(([k, x]) => [k, said(x)]).filter(([, x]) => x));
  return { name, scene, scores: { ...scores }, fixes: fx, note: said(note) };
}

// An earlier sheet, in one line: when it was kept, its verdict, its two weakest lines with their scores.
export function pastLine(sheet, e) {
  const v = verdict(sheet, e.scores || {});
  const verdictWord = v.passes ? "passes the skill's rule" : v.done ? "below the skill's rule" : `${v.scored} of ${(sheet.lines || []).length} lines scored`;
  const weak = v.weakest.map((id) => `${areaOf(sheet, id)} ${e.scores[id]}`).join(", ");
  return [whenWord(e.at) || "Kept", verdictWord, weak ? `weakest: ${weak}` : ""].filter(Boolean).join(" · ");
}

// Where a sheet scored but not yet kept is held: by film and by the scene as it is called, so it never shows on another
// film's sheet, nor on a scene a new plan gave the same id.
export const draftKey = (name, sc) => JSON.stringify([name || "", (sc && sc.id) || "", (sc && sc.title) || ""]);

// The scene a shot is in, or null.
export const sceneOf = (p, sid) => ((p && p.scenes) || []).find((sc) => (sc.shots || []).includes(sid)) || null;
// Whether a fold of review mode is open (it stays open from take to take, and from shot to shot).
export const lookOpen = (folds, which) => !!(folds && folds[which]);
