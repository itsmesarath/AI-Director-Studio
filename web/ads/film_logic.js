// AI Director Studio: changing a film by hand, copying it and bringing an older plan up to date. The rules, with no
// page in them (tests/js/ads_w2_film.test.mjs). Nothing here sends a request.

const base = (project, id) => { const it = project.library[id]; return it && it.base && project.library[it.base] ? it.base : id; };
const many = (n, one, more) => `${n} ${n === 1 ? one : more}`;
const list = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`);

// ---- Add a shot
// The shots a new one can follow, in film order: [[id, words]]. The last shot of each scene says that it is.
export function afterChoices(project) {
  return project.scenes.flatMap((sc) => sc.shots.filter((sid) => project.shots[sid]).map((sid, i, all) => {
    const sh = project.shots[sid], what = String(sh.title || sh.action || "").trim();
    return [sid, `${sid}${what ? ": " + (what.length > 48 ? what.slice(0, 45) + "..." : what) : ""}${i === all.length - 1 ? ` (the end of scene ${sc.id})` : ""}`];
  }));
}
// Which shot a new one follows when the dialog opens: the one asked for, else the shot that is selected, else the film's last.
export function afterDefault(project, sel, asked) {
  const order = afterChoices(project).map((c) => c[0]);
  if (asked && order.includes(asked)) return asked;
  return sel && sel.kind === "shot" && order.includes(sel.id) ? sel.id : order[order.length - 1] || null;
}

// ---- Who is in it
// One row for each person and thing in the Library (a folder counts once): is it in the shot, and is it in view when
// the shot starts. A row carries the version the shot uses, when it uses one of the folder; else the folder's base.
// A shot that keeps no list has everyone in view.
export function whoRows(view, sh) {
  const p = view.project, used = (sh.uses || []).filter((u) => u.role === "person" || u.role === "object").map((u) => u.item);
  const listed = Array.isArray(sh.first) ? new Set(sh.first.map((i) => base(p, i))) : null;
  const rows = [], seen = new Set();
  const add = (id, inShot) => {
    const b = base(p, id), it = p.library[id];
    if (!it || seen.has(b) || (it.kind !== "person" && it.kind !== "object")) return;
    seen.add(b);
    rows.push({ id, base: b, kind: it.kind, name: (view.names || {})[id] || it.name, inShot, inView: inShot && (!listed || listed.has(b)) });
  };
  used.forEach((id) => add(id, true));  // the shot's own, in the shot's order, then the rest of the Library
  for (const kind of ["person", "object"]) for (const it of Object.values(p.library)) if (it.kind === kind && !it.base) add(it.id, false);
  return rows;
}
// What the dialog sends: { items, first }. `first` is null (everyone) when the shot kept no list and nobody was
// unticked; otherwise the ids in view.
export function whoToSend(sh, rows) {
  const inShot = rows.filter((r) => r.inShot);
  const all = inShot.every((r) => r.inView);
  return { items: inShot.map((r) => r.id), first: all && !Array.isArray(sh.first) ? null : inShot.filter((r) => r.inView).map((r) => r.id) };
}
// The people and things being taken out that the shot's kept take was made with: their names. The server refuses to
// take them out unless it is told to, so the dialog asks first.
export function keptWith(view, sh, rows) {
  const kept = (sh.takes || []).find((t) => t.n === sh.kept);
  const made = (kept && kept.inputs && kept.inputs.items) || {};
  const staying = new Set(rows.filter((r) => r.inShot).map((r) => r.id));
  return (sh.uses || []).filter((u) => (u.role === "person" || u.role === "object") && !staying.has(u.item) && u.item in made).map((u) => (view.names || {})[u.item] || u.item);
}
export function whoWord(sh, rows, held) {
  const n = rows.filter((r) => r.inShot).length, later = rows.filter((r) => r.inShot && !r.inView).map((r) => r.name);
  if (held.length) return `${sh.id}'s kept take was made with ${list(held)} in the shot. Taken out, the take is kept and reads Needs redoing.`;
  if (!n) return "Nobody and nothing is in the shot: its still is the place alone.";
  if (!later.length) return "Everyone in the shot is in view when it starts.";
  const boxed = boxedLater(sh, rows);
  return `${list(later)} ${later.length === 1 ? "comes" : "come"} in after the shot starts: not in the still, and the clip says when.`
    + (boxed.length ? ` ${boxed.length === 1 ? "The box of " + boxed[0] + " in the blocking is kept, and is" : "The boxes of " + list(boxed) + " in the blocking are kept, and are"} not used for the still.` : "");
}
// Those who come in later and have a box in the shot's blocking (among its boxes, or set aside by an earlier save): their
// names. The server keeps such a box (set aside in the blocking's `later`) and gives it back when they are in view again.
export function boxedLater(sh, rows) {
  const bl = sh.blocking || {}, has = new Set([...Object.keys(bl.boxes || {}), ...Object.keys(bl.later || {})]);
  return rows.filter((r) => r.inShot && !r.inView && (has.has(r.id) || has.has(r.base))).map((r) => r.name);
}
// What is said of a box, in the two dialogs that can say someone comes in later.
export const BOX_KEPT = "A box they have in the shot's blocking is kept, and is not used for the still.";

// In the inspector's list of what goes into a shot: when the shot keeps a list, each person and thing says which side of it they are on.
export function laterWord(sh, project, id) {
  const it = project.library[id];
  if (!Array.isArray(sh.first) || !it || (it.kind !== "person" && it.kind !== "object")) return "";
  return sh.first.some((i) => base(project, i) === base(project, id)) ? ", in view when the shot starts" : ", comes in after the shot starts";
}

// ---- Make a copy
const NAME = /^[A-Za-z0-9][A-Za-z0-9_\- ]{0,63}$/;
// Why a name cannot be used for a project, or "". `taken`: the names there are (a folder's name is not case-sensitive on this computer).
export function nameProblem(name, taken) {
  const n = String(name || "");
  if (!n.trim()) return "Give the copy a name.";
  if (!NAME.test(n) || n.trim() !== n) return "A name is letters, numbers, spaces, - and _ (up to 64), starting with a letter or a number.";
  return (taken || []).some((t) => String(t).toLowerCase() === n.toLowerCase()) ? `There is already a project called ${n}.` : "";
}
// A free name for a copy: "lamp copy", then "lamp copy 2", ...
export function copyName(name, taken) {
  const stem = `${String(name).slice(0, 54)} copy`;
  for (let k = 1; k < 1000; k++) { const n = k === 1 ? stem : `${stem} ${k}`; if (!nameProblem(n, taken)) return n; }
  return stem;
}
export function copyWord(done) {
  const mb = done.bytes / 1024 / 1024;
  return `${done.name} is a copy: ${many(done.files, "file", "files")}, ${mb >= 1024 ? (mb / 1024).toFixed(1) + " GB" : Math.max(1, Math.round(mb)) + " MB"}. The original was only read.`;
}

// ---- Bring this film up to date
// The note raised when such a film is opened: what it has not got, in one sentence. "" when there is nothing to say.
export function upgradeNote(u) {
  if (!u || !u.offer) return "";
  const parts = [u.shots ? `${many(u.shots, "shot does", "shots do")} not say who is in view when ${u.shots === 1 ? "it starts" : "they start"}` : "",
    u.sheets ? `${many(u.sheets, "person reads", "people read")} as a group` : "", u.sizes ? `${many(u.sizes, "person or thing has", "people and things have")} no size` : ""].filter(Boolean);
  return parts.length ? `This film was planned by an earlier Studio: ${list(parts)}.` : "";
}
// What is ticked when the dialog opens: nothing. The rule reads names, and cannot tell "Anjana holding the baby" from
// a shot the baby is not in, so a list that takes anyone out of view is never ticked for you: every shot keeps
// everyone in view until its own box is ticked. No sheet line and no guessed size either.
export function upgradeTicks(prop) {
  return { shots: Object.fromEntries(prop.shots.map((s) => [s.id, false])), sheets: Object.fromEntries(prop.sheets.map((g) => [g.id, false])),
    lines: Object.fromEntries(prop.sheets.map((g) => [g.id, g.line])), sizes: false };
}
// Tick all of these, or none: only the shots whose list would take someone out of view have a box.
export function tickShots(prop, ticks, on) {
  for (const s of prop.shots) ticks.shots[s.id] = !!on && !!s.changes;
  return ticks;
}
export const allTicked = (prop, ticks) => prop.shots.some((s) => s.changes) && prop.shots.every((s) => !s.changes || ticks.shots[s.id]);
// What one press sends. Every shot on the list gets a list of its own (the rule's when ticked, everyone when not), so
// the film is settled; a sheet line only when ticked and not empty; the guessed sizes only on their own tick.
export function upgradeChoices(prop, ticks) {
  return { first: Object.fromEntries(prop.shots.map((s) => [s.id, ticks.shots[s.id] ? s.first : s.everyone])),
    sheets: Object.fromEntries(prop.sheets.filter((g) => ticks.sheets[g.id] && String(ticks.lines[g.id] || "").trim()).map((g) => [g.id, String(ticks.lines[g.id]).trim()])),
    sizes: !!ticks.sizes };
}
// One shot of the proposal in words: who would come in later if its box is ticked, by name, and who would stay in view.
export function shotWord(s, names) {
  const nm = (ids) => list(ids.map((i) => names[i] || i));
  if (!s.everyone.length) return "Nobody is in this shot: it starts on the place alone.";
  if (!s.changes) return `${nm(s.everyone)}: in view from the start, as now.`;
  const later = `${nm(s.later)} ${s.later.length === 1 ? "comes" : "come"} in later`;
  if (!s.sure) return `These words name nobody. Ticked: the shot starts on the place alone, and ${later}.`;
  return `Ticked: ${later}, and only ${nm(s.first)} ${s.first.length === 1 ? "is" : "are"} in view when it starts.`;
}
// The words a shot's list was read from: its own sentence for its first moment when it has one, then its first cut.
export const readFrom = (s) => [s.opens ? `As the shot opens: ${s.opens}` : "", s.opening ? `First cut: ${s.opening}` : ""].filter(Boolean).join(" · ") || s.title || "No words for its first cut";
// The shots whose words name everyone in them: nothing to tick.
export function sameWord(same, more) {
  const ids = same.map((s) => s.id).join(", ");
  return same.length === 1 ? `One${more ? " more" : ""} shot stays as it is: its words name everyone in it (${ids}).`
    : `${same.length}${more ? " more" : ""} shots stay as they are: their words name everyone in them (${ids}).`;
}
// The dialog's first sentence. "An earlier Studio" is said only of a film this Studio did not plan (`planned_here`, from
// the server): a film planned today by rules has no list of who is in view either, and no earlier Studio made it.
export function upgradeLead(prop) {
  return prop && prop.planned_here ? "This film's plan does not yet say all that a plan can say: who is in view when each shot starts, how a group is shown and how big things are. Tick what to take."
    : "An earlier Studio planned this film. A plan now also says who is in view when each shot starts, how a group is shown and how big things are. Tick what to take.";
}
// What the press would do to stills that are approved now, and to kept clips (`clips`: the shots whose kept clip would
// read Needs redoing; a server that sends none names stills only).
export function redoWord(redo, clips = []) {
  const kept = clips.length ? `${clips.length === 1 ? "kept clip" : "kept clips"} of ${list(clips)}` : "";
  if (!redo.length) return kept ? `The ${kept} ${clips.length === 1 ? "was" : "were"} made with someone in view who would now come in later. ${clips.length === 1 ? "It is" : "They are"} kept, and will read Needs redoing.` : "";
  return `${many(redo.length, "approved still was", "approved stills were")} made with someone in view who would now come in later (${redo.join(", ")}). `
    + `${redo.length === 1 ? "It is" : "They are"} kept, and will read Needs redoing.` + (kept ? ` The ${kept} will read Needs redoing too.` : "");
}
export function doneWord(done) {
  if (done.left) return "Left as it is. It is still in the menu: Bring this film up to date.";
  const parts = [done.first.length ? many(done.first.length, "shot now says", "shots now say") + " who is in view at the start" : "", done.sheets.length ? many(done.sheets.length, "sheet line", "sheet lines") + " set" : "",
    done.sizes.length ? many(done.sizes.length, "size", "sizes") + " set from the guesses" : ""].filter(Boolean);
  const clips = done.redo_clips || [];
  return (parts.length ? `${list(parts)}.` : "Nothing was changed.") + (done.redo.length ? ` ${many(done.redo.length, "still reads", "stills read")} Needs redoing: ${done.redo.join(", ")}.` : "")
    + (clips.length ? ` ${many(clips.length, "kept clip reads", "kept clips read")} Needs redoing: ${clips.join(", ")}.` : "")
    + (done.backup ? ` The film as it was before this press is kept in its folder: ${done.backup}.` : "");
}
