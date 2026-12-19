// AI Director Studio: the words of the delete dialogs and the bin. Pure: no DOM, no requests (tested with node --test).
// Project moves are immediate and reversible. Only Empty the bin requires typing.

export const MOVE_WORD = "BIN";        // sent by the dialog's Move to the bin button
export const PROJECT_WORD = "DELETE";  // API token for a reversible project move
export const EMPTY_WORD = "EMPTY";     // typed to empty a bin for good
export const KIND_WORD = { item: "Library", version: "Picture", scene: "Scene", shot: "Shot", take: "Take", still: "Still", project: "Film" };
export const RESTORE_LINE = "You can restore it from the bin.";

const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const dot = (s) => (/[.!?]$/.test(s) ? s : s + ".");

export function sizeWord(bytes) {
  const n = Number(bytes) || 0;
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)} GB`;
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return n ? `${Math.max(1, Math.round(n / 1024))} KB` : "0 KB";
}

// "2026-11-20T10:15:03" -> "2026-11-20 10:15"
export const dateWord = (iso) => (iso ? String(iso).slice(0, 16).replace("T", " ") : "an unknown time");

// a typed confirm counts only when it is the word itself (spaces round it are forgiven, other letters are not)
export const typed = (value, word) => String(value || "").trim() === word;

const filesLine = (pre) => `${plural(pre.files || 0, "file")}, ${pre.size || sizeWord(pre.bytes)}. ${RESTORE_LINE}`;

// What a shot holds, for the lists in the scene and shot dialogs.
export function shotHolds(sh) {
  const stills = ((sh && sh.still && sh.still.versions) || []).length, takes = ((sh && sh.takes) || []).length;
  const layouts = ((sh && sh.layout && sh.layout.versions) || []).length;
  const parts = [plural(stills, "still"), plural(takes, "clip")];
  if (layouts) parts.splice(1, 0, plural(layouts, "layout"));
  return parts.join(", ");
}

// The dialog for one delete -> {title, lines: [sentences], button, send: {the flags the press sends}}.
// `pre` is the server's look at what would go (GET /ads/api/bin/preview); `project` and `names` are the page's own.
export function deleteWords(kind, pre, project, names = {}) {
  const lib = (project && project.library) || {}, shots = (project && project.shots) || {}, flags = pre.flags || {};
  const notes = (pre.notes || []).map((s) => dot(cap(s)));
  const name = (id) => names[id] || (lib[id] && lib[id].name) || id;
  const affected = pre.affected || {};
  const also = (pre.also || []).map((s) => dot(cap(s)));  // what else goes or waits: the server's own sentences
  if (kind === "item") {
    const ids = affected.items || [];
    const lines = ids.map((id) => `${name(id)}: ${plural(((lib[id] && lib[id].versions) || []).length, "picture")}`);
    const used = affected.shots || [];
    if (used.length === 1) lines.push(`Taken out of ${used[0]} (its still and clip will need redoing).`);
    else if (used.length) lines.push(`Taken out of these shots: ${used.join(", ")} (their stills and clips will need redoing).`);
    lines.push(...also, filesLine(pre));
    return { title: `Delete ${pre.label}?`, lines, button: "Move to the bin", send: {} };
  }
  if (kind === "version") {
    const lines = [];
    if (flags.approved) lines.push(`${pre.label.split(", picture")[0]} will have no approved picture. Shots that use it will be blocked until another is approved.`);
    lines.push(...also, filesLine(pre));
    return { title: `Delete ${pre.label}?`, lines, button: "Move to the bin", send: flags.approved ? { accept_none: true } : {} };
  }
  if (kind === "scene" || kind === "shot") {
    const lines = (affected.shots || []).map((sid) => `${sid}: ${shotHolds(shots[sid])}`);
    return { title: `Delete ${pre.label}?`, lines: [...lines, ...notes, ...also, filesLine(pre)], button: "Move to the bin", send: {} };
  }
  if (kind === "take") {
    const sid = (affected.shots || [])[0], n = pre.label.split(" take ")[1];
    const t = ((shots[sid] && shots[sid].takes) || []).find((x) => String(x.n) === String(n));
    const fps = Number(project && project.fps) || 0;
    const lines = t && t.frames && fps ? [`Take ${n}, ${(t.frames / fps).toFixed(1)} s${t.width && t.height ? `, ${t.width} x ${t.height}` : ""}.`] : [];
    if (flags.kept) lines.push(`Take ${n} is the kept take. The Cut will have no clip for ${sid}.`, ...notes);
    lines.push(...also, filesLine(pre));
    return { title: `Delete ${pre.label}?`, lines, button: "Move to the bin", send: flags.kept ? { unkeep: true } : {} };
  }
  if (kind === "still") {
    const sid = (affected.shots || [])[0], n = pre.label.split(" still ")[1];
    const lines = flags.approved ? [`Still ${n} is the approved still. ${sid} will have no approved still until another is approved.`] : [];
    lines.push(...also, filesLine(pre));
    return { title: `Delete ${pre.label}?`, lines, button: "Move to the bin", send: flags.approved ? { unapprove: true } : {} };
  }
  return { title: `Delete ${pre.label}?`, lines: [filesLine(pre)], button: "Move to the bin", send: {} };
}

// Emptying: every entry the dialog shows, the total, and the word. Only entries that can be emptied are listed.
export function emptyWords(entries) {
  const list = (entries || []).filter((e) => e.state === "in_bin");
  const total = list.reduce((a, e) => a + (Number(e.bytes) || 0), 0);
  return { title: "Empty the bin?", entries: list.map((e) => e.entry),
    lines: [...list.map((e) => `${e.label} · ${dateWord(e.at)} · ${sizeWord(e.bytes)}`), `${plural(list.length, "entry", "entries")}, ${sizeWord(total)} in all.`,
      `These files are removed for good. Type ${EMPTY_WORD} to confirm.`],
    button: "Empty the bin", word: EMPTY_WORD, can: list.length > 0 };
}

// One row of a bin page.
export function binRow(e) {
  return { tape: KIND_WORD[e.kind] || "Entry", label: e.label, meta: `${dateWord(e.at)} · ${sizeWord(e.bytes)}`,
    action: e.state === "partial" ? "put_back" : e.restorable ? "restore" : null, why: e.restorable ? "" : e.why_not || "" };
}

export const movedWord = (r) => `${r.label} moved to the bin` + (r.note ? `. ${dot(r.note)}` : "");
export const restoredWord = (r) => `${r.restored} is back` + (r.note ? `. ${dot(r.note)}` : "");
