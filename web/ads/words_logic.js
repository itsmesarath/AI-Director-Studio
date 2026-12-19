// AI Director Studio: the Library's words. What each box asks for, the notes on a description, and how a Location and
// characters picture is framed. No page in it (tested with node --test).

// What the main box of the Edit dialog asks for, by kind. The words go into the prompt word for word.
const HINTS = {
  person: "Everything that stays the same in every shot, in this order: age and build; skin or fur; face; hair; each piece of clothing with its colour and cloth; ornaments; hands and feet; the one mark. About 100 to 200 words. It goes into the prompt word for word.",
  place: "The place as it is at any hour: what it is; the ground in front; the fixed things in the middle, each with where it is, its material and colour; what is far. About 110 to 150 words. Keep people, the hour and the camera out of it.",
  object: "The object alone: its shape, what it is made of, its colour and finish, its parts and markings. About 40 to 80 words. Keep people's names out of it.",
  voice: "One sentence: age, pitch, pace and feeling, such as a calm, warm, low woman's voice, unhurried. It goes into every clip this voice speaks in, word for word.",
};
export const hintFor = (kind) => HINTS[kind] || HINTS.object;

// The other boxes: a person's one line and close-ups, a place's camera line and its light.
export const BOX_HINT = {
  short: "What they are known by from across a room: colouring, hair, the main garment and its colour. Used when they share a picture with others.",
  close: "Kept for close-ups. No prompt uses it yet.",
  view: "From where the place is seen, for example: Wide view from the gate at standing height, the whole yard in frame.",
  light: "Where this light comes from in this place, what it falls on and what stays in shadow.",
};

// Which words a place's pictures use, said in its Edit dialog. `ownFirst`: the server's own_words list holds it
// (project.own_words_first); `own` and `shared`: the words in the box here and the film's shared words for the place.
const flat = (t) => String(t || "").split(/\s+/).filter(Boolean).join(" ").replace(/\.$/, "");
export function placeWordsLine(ownFirst, own, shared) {
  const o = flat(own), s = flat(shared);
  if (!s || o === s) return "The place's pictures and close stills use the words in this box.";
  if (ownFirst) return o ? "The place's pictures and close stills use the words in this box. The film's shared words for this place (Story, Look and places) are used only when this box is empty."
    : "This box is empty, so the place's pictures and close stills use the film's shared words for this place (Story, Look and places).";
  return "The place's pictures and close stills use the film's shared words for this place (Story, Look and places), not this box. Change the words here and save to use them instead.";
}

export function countWords(text) {
  const t = String(text || "").trim();
  return t ? t.split(/\s+/).length : 0;
}
export const wordsWord = (n) => `${n} ${n === 1 ? "word" : "words"}`;

// What the planner chose for an item (its `chosen` list), as one line; "" when it chose nothing.
export function chosenLine(chosen) {
  const list = (Array.isArray(chosen) ? chosen : []).map((x) => String(x || "").trim()).filter(Boolean);
  return list.length ? `Chosen by the planner when the film was planned: ${list.join("; ")}` : "";
}
// The plan's `chosen` ({item name: [phrases]}) as rows for the plan dialog: [name, "a; b; c"].
export function chosenRows(chosen) {
  return Object.entries(chosen && typeof chosen === "object" ? chosen : {})
    .map(([name, list]) => [name, (Array.isArray(list) ? list : []).map((x) => String(x || "").trim()).filter(Boolean).join("; ")])
    .filter(([, t]) => t);
}

// The Library's notes (word_notes: {item id: [{rule, text, where}]}, the film's look under "") grouped for the list:
// the film-wide note first, then the items in Library order (`order`, a list of ids; by default the order they came in).
export function groupNotes(wordNotes, names = {}, order = null) {
  const wn = wordNotes && typeof wordNotes === "object" ? wordNotes : {};
  const out = [];
  if ((wn[""] || []).length) out.push({ id: "", name: "The film's look", notes: wn[""] });
  const ids = (order || Object.keys(wn)).filter((id, i, a) => id && a.indexOf(id) === i && (wn[id] || []).length);
  for (const id of Object.keys(wn)) if (id && (wn[id] || []).length && !ids.includes(id)) ids.push(id);  // any the order left out come last
  for (const id of ids) out.push({ id, name: names[id] || id, notes: wn[id] });
  return out;
}
export const noteCount = (wordNotes) => Object.values(wordNotes && typeof wordNotes === "object" ? wordNotes : {}).reduce((a, l) => a + (Array.isArray(l) ? l.length : 0), 0);

// ---- Location and characters: the frame
export const SIZES = ["EWS", "WS", "MWS", "MS", "MCU", "CU", "ECU"];
export const SIZE_WORD = { EWS: "Extreme wide", WS: "Wide", MWS: "Medium wide", MS: "Medium", MCU: "Medium close-up", CU: "Close-up", ECU: "Extreme close-up" };

// The frame a run card is asked with ({size, angle, camera, light}): empty fields are left out, the size goes in capitals,
// an angle the plan gave is sent back as it was. null when nothing is said.
export function frameBody(m) {
  const f = (m && m.frame) || {};
  const out = {};
  for (const k of ["size", "angle", "camera", "light"]) {
    const v = String(f[k] == null ? "" : f[k]).trim();
    if (v) out[k] = k === "size" ? v.toUpperCase() : k === "angle" ? f[k] : v;
  }
  return Object.keys(out).length ? out : null;
}

// A run card's warnings in the order it reads them: who is in the picture, then the words, then sizes. The server sends
// them in that order; this keeps it when warnings come from more than one place.
const WHO = /is not one of the pictures|was added because the words name|No place is among the references|nobody is among the references|sacred or revered figure/i;
const SIZE = /\bsize\b|per cent of the frame|is not placed|is a draft \(/i;
export function orderWarnings(list) {
  const rank = (w) => (WHO.test(w) ? 0 : SIZE.test(w) && !/choose a size under The frame/i.test(w) ? 2 : 1);
  return (list || []).map((w, i) => [rank(String(w)), i, w]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map((x) => x[2]);
}

// The people a run card's words name who are not among its pictures and have an approved picture: each can be added
// with one press. -> [{id, name}]
export function namedNotGiven(warnings, library, refs = []) {
  const lib = library || {}, out = [];
  for (const w of warnings || []) {
    const m = /^The words name (.+?), who is not one of the pictures/.exec(String(w));
    if (!m) continue;
    const ok = Object.values(lib).filter((o) => o && o.kind === "person" && o.name === m[1] && !refs.includes(o.id)
      && (o.versions || []).some((v) => v.n === o.approved && v.file));
    const pick = ok.find((o) => !o.base) || ok[0];
    if (pick && !out.some((x) => x.id === pick.id)) out.push({ id: pick.id, name: pick.name });
  }
  return out;
}

// Make all's list: what a row says beside its name about its words and who was added.
const names = (list) => (list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`);
export function rowExtras(row) {
  const n = Number(row && row.notes) || 0;
  const added = ((row && row.added) || []).map((a) => a.name || a.id).filter(Boolean);
  return { look: n ? `${n} to look at` : "", added: added.length ? `with ${names(added)}, named in its words` : "" };
}
export const anyNotes = (list) => (list || []).some((r) => r.ready && Number(r.notes) > 0);
export const NOTES_ABOVE = "Some pictures have words to look at. They can be made as they are; better words give better pictures.";
// Story > Look and places > Choose a style. The options of the select (the film's own words first), the line under it,
// and what a choice sends on Save: the chosen style and lighting, only when they differ from what the film has.
export const STYLE_HELP = "Choosing a style fills the film's look words; you can edit them after. Nothing is made until you press Make.";
export function styleChoices(styles) {
  return [["", "No style chosen: the film's own words"], ...(Array.isArray(styles) ? styles : []).map((s) => [s.slug, s.name])];
}
// The description under the select, without lighting presets or the closing filler.
export function styleLine(style) {
  const d = style ? String(style.description || "").trim() : "";
  return d.split(/(?<=[.!?])\s+/).filter((s) => s && !/^Lighting:/i.test(s) && !/^Usable for /i.test(s)).join(" ");
}
// What the look box holds after a choice. `own`: the box when the dialog opened (the film's own words). Back to "No style
// chosen" puts them back; another style replaces the box only while it holds the previous style's words or nothing, so
// words typed in the box are never overwritten without a word.
export function lookAfterChoice(box, own, prev, next) {
  const now = String(box || ""), same = (a, b) => a.replace(/\s+/g, " ").trim() === String(b || "").replace(/\s+/g, " ").trim();
  const untouched = !now.trim() || same(now, own) || (prev && prev.film_look && same(now, prev.film_look));
  if (!next) return untouched ? String(own || "") : now;
  return untouched && next.film_look ? next.film_look : now;
}
// When the Prompter was later set to another style for the whole film, the look dialog says so.
export function prompterNote(settings, styles) {
  const st = settings || {}, pm = ((st.prompter || {}).style || {}).slug || "";
  if (!pm || pm === (st.style || "")) return "";
  const s = (Array.isArray(styles) ? styles : []).find((x) => x.slug === pm);
  return `The Prompter starts this film's shots with ${s ? s.name : pm}. Choosing a style here sets it for both.`;
}
export function lookChoice(chosen, variant, settings) {
  const st = settings || {}, have = st.style || "", haveV = st.style_variant || "";
  if ((chosen || "") === have && (!chosen || (variant || "") === haveV)) return {};
  return { look_style: chosen || "", look_variant: chosen ? (variant || "") : "" };
}
