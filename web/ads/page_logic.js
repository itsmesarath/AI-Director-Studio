// Small rules the pages follow when they word or read something, with no page in them (tested with node --test).
// Nothing here sends a request.

const cap = (t) => { const s = String(t || "").trim(); return s ? s[0].toUpperCase() + s.slice(1) : ""; };
const stop = (t) => (/[.!?]$/.test(t) ? t : t + ".");
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// A time the server wrote ("2026-11-16T14:02:11") as the page says it: "16 Nov 2026 at 14:02". Read as written,
// with no time zone sums. "" when it is not such a time.
export function whenWord(iso) {
  const m = String(iso || "").match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/);
  if (!m || !MONTHS[Number(m[2]) - 1]) return "";
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]} at ${m[4]}:${m[5]}`;
}

// ---------------------------------------------------------------- the opening page: a project that cannot be read
// p: {error, backups, newest: {rev, file, at} | null}. -> { text, button }: what is wrong and what can be done, and
// the label of the one press that goes back to the newest backup ("" when there is none to go back to).
export function restoreWord(p) {
  const raw = String((p && p.error) || "").trim();
  const what = !raw || /^project\.json cannot be read\.?$/i.test(raw) ? "This project's file (project.json) cannot be read." : stop(cap(raw));
  const nw = p && p.newest;
  if (!nw || nw.rev == null) return { text: `${what} There is no backup to go back to. Nothing in its folder was changed.`, button: "" };
  const at = whenWord(nw.at);
  return { text: `${what} Its newest backup is revision ${nw.rev}${at ? `, saved ${at}` : ""}.`, button: `Go back to revision ${nw.rev}` };
}

// ---------------------------------------------------------------- Bring in an old project: what changed in the words
// The importer takes H3's labels out and cuts a sound or music over 400 to whole sentences, each with a note naming the
// shot (ads/importer.py). The notes are kept with the project; the page says them in one note that stays until it is
// dismissed, with a button that lists them (review, 2026-11-26: one passing note each was gone in five seconds).
export function importNotesLine(n) {
  const k = Number(n) || 0;
  if (!k) return "";
  return `The words of the old project were changed in ${k} ${k === 1 ? "place" : "places"} on the way in. Read ${k === 1 ? "it" : "them"} before you make anything.`;
}

// ---------------------------------------------------------------- the Library's count
// summary.extra = {done, of}: Library pictures no shot uses. They are not work left; the page says how many there are.
export function extraWord(extra) {
  const of = Number((extra && extra.of) || 0), done = Number((extra && extra.done) || 0);
  if (!of) return "";
  return ` · ${of} more that no shot uses${done ? ` (${done} approved)` : ""}`;
}

// ---------------------------------------------------------------- Edit the shot: spoken lines, one per row
// A line is written NAME: words, or NAME (softly): words. A voice from off screen is NAME (V.O.): words; the mark
// must come back from the row, or the server takes the line for speech on screen.
const OFF = /^(v\.?\s?o\.?|o\.?\s?s\.?|off[ -]?screen|voice[ -]?over)$/i;

export function lineRow(l) {
  return `${l.speaker}${l.off_screen ? " (V.O.)" : ""}${l.delivery ? ` (${l.delivery})` : ""}: ${l.text}`;
}

// -> {speaker, delivery, text, off_screen?}, or null for an empty row. Throws with a sentence when a row has no name.
export function parseLine(row) {
  const r = String(row || "").trim();
  if (!r) return null;
  const m = r.match(/^([^:(]+?)\s*((?:\([^)]*\)\s*)*):\s*(.+)$/);
  if (!m) throw new Error(`Write each spoken line as NAME: words. This row has no name: "${r.slice(0, 40)}"`);
  const marks = [...m[2].matchAll(/\(([^)]*)\)/g)].map((x) => x[1].trim()).filter(Boolean);
  const off = marks.some((x) => OFF.test(x));
  const out = { speaker: m[1].trim(), delivery: marks.filter((x) => !OFF.test(x)).join(", "), text: m[3].trim() };
  if (off) out.off_screen = true;
  return out;
}
export const parseLines = (text) => String(text || "").split("\n").map(parseLine).filter(Boolean);

// A cut's camera angle as the dialog shows it: its own `angle`, else what follows the size in its framing
// ("MS, low angle" -> "low angle"). Eye level is no angle: the box is then empty.
export function angleOf(cut) {
  let a = cut && cut.angle;
  if (a == null) { const m = String((cut && cut.framing) || "").match(/^\s*[A-Za-z]+\s*[,;:–—-]\s*(.+)$/); a = m ? m[1] : ""; }
  a = String(a || "").replace(/\s+/g, " ").trim().replace(/^[ .,;:]+|[ .,;:]+$/g, "");
  return /^eye[ -]?level$/i.test(a) ? "" : a;
}

// How long a shot can be: one clip holds 15 s; a shot that carries on from the clip before plays that clip's last
// frames first (22, or 39 with sound), so it can be 14 s, or 13 s with sound. The film's first shot carries nothing.
export function longestShot(join, first) {
  if (first) return 15;
  return join === "motion" ? 14 : join === "motion_sound" ? 13 : 15;
}
export function lengthHelp(join, first) {
  const max = longestShot(join, first);
  return max === 15 ? "One clip: 3 to 15 seconds." : `One clip: 3 to ${max} seconds. This shot carries on from the clip before, whose last frames play first in its clip.`;
}

// ---------------------------------------------------------------- a clip's run card: where each spoken line lands
// said_in: [{cut, speaker, by}] from the clip's dry run. by: speaks | named | default | off_screen | narration.
export function saidWord(said_in) {
  const BY = { speaks: "", named: "", default: " (no cut names the speaker, so it is put here)", off_screen: ", from off screen", narration: "" };
  return (said_in || []).map((x) => (x.by === "narration" ? `The narration is heard in cut ${x.cut}` : `${x.speaker} speaks in cut ${x.cut}${BY[x.by] || ""}`)).join(". ") + ((said_in || []).length ? "." : "");
}

// ---------------------------------------------------------------- the Cut: what an export measured
// The newest export's loudness record. -> { text, bad } or null when it was made before exports were measured.
export function loudnessWord(l) {
  const text = String((l && l.text) || "").trim();
  return text ? { text, bad: l.on_target === false } : null;
}
// The sentence in the Export dialog: what the export aims for. It is measured after it is written, and never written twice.
export function aimWord(loud) {
  return `Sound is mastered to aim for ${loud.I} LUFS with peaks under ${loud.TP} dBTP. What the file measures is shown after it is written.`;
}

// ---------------------------------------------------------------- Edit the shot: continuity (ads/continuity.py reads it)
// Which side of the frame each person is on as the shot opens, where they look, a thing's state as the shot opens, whose
// earlier state ends here, and a cut that crosses the line on purpose. The server checks it all (project.edit_shot).
export const SIDE_CHOICES = [["", "Not said"], ["left", "Left"], ["right", "Right"]];
export const baseOf = (lib, id) => { const b = lib[id] && lib[id].base; return b && lib[b] ? b : id; };
// Which way each person faces and how the camera sees them (one word, or several joined by "then"), and how anyone or
// anything moves (free words): a clip made from reference pictures has no still to fix them (project.FACINGS, VIEWS).
export const FACING_WORDS = ["frame left", "frame right", "toward the camera", "away from the camera"];
export const VIEW_WORDS = ["front", "three-quarter", "side", "back", "three-quarter back"];
export const FACING_HELP = `One of: ${FACING_WORDS.join(", ")}. When they turn, join them with "then": away from the camera then frame left.`;
export const VIEW_HELP = `One of: ${VIEW_WORDS.join(", ")}, joined with "then" when it changes.`;
export const PATH_HELP = "Which way it goes, relative to the frame and the camera: climbs the steps away from the camera, then turns to frame left.";
// What each hand holds as the shot opens (The Red Kite, H1): a person holding two things gets one sentence per hand,
// written by the app with each thing's look and its side of the frame (ads/detail.py). Kept by the folder's base.
export const HANDS_HELP = "Only when they hold two things. The app then says which hand holds which, how each thing looks, and on which side of the frame each hand is when they face toward or away from the camera.";
export function handChoices(rows) {
  return [["", "Nothing said"], ...rows.filter((r) => r.kind === "object").map((r) => [r.id, r.name])];
}
export function continuityRows(sh, lib) {
  const sides = sh.sides || {}, looks = sh.looks || {}, facing = sh.facing || {}, views = sh.views || {}, paths = sh.paths || {}, hands = sh.hands || {};
  const uses = (sh.uses || []).filter((u) => (u.role === "person" || u.role === "object") && lib[u.item]);
  const thingOf = (id) => { const u = id ? uses.find((x) => x.role === "object" && (x.item === id || baseOf(lib, x.item) === baseOf(lib, id))) : null; return u ? u.item : ""; };
  return uses.map((u) => {
    const b = baseOf(lib, u.item), of = (d) => d[b] || d[u.item] || "";
    const row = { id: u.item, kind: u.role, name: lib[u.item].name, side: of(sides), look: of(looks), state: u.job || "", ends: !!u.exit, facing: of(facing), view: of(views), path: of(paths) };
    if (u.role === "person") { const hh = hands[b] || hands[u.item] || {}; row.right = thingOf(hh.right); row.left = thingOf(hh.left); }
    return row;
  });
}
export function continuityFields(rows, crosses) {
  const sides = {}, looks = {}, states = {}, ends = [], facing = {}, views = {}, paths = {}, hands = {};
  for (const r of rows) {
    if (r.kind === "person") {
      sides[r.id] = r.side || ""; looks[r.id] = String(r.look || "").trim();
      facing[r.id] = String(r.facing || "").trim(); views[r.id] = String(r.view || "").trim();
      hands[r.id] = { right: r.right || "", left: r.left || "" };
    } else states[r.id] = String(r.state || "").trim();
    paths[r.id] = String(r.path || "").trim();
    if (r.ends) ends.push(r.id);
  }
  return { sides, looks, states, ends, crosses_line: !!crosses, facing, views, paths, hands };
}
