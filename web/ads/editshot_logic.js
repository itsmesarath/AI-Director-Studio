// Edit the shot, the pure parts (Phase A, 2026-11-24): camera cuts and the moments inside one take, the prompt H3 will
// read split at the camera cuts, and the H3 labels taken out of a pasted field. No DOM: tested with node --test.
import { dropLine, afterLine } from "./guard_logic.js";

// Make it one take: the first camera cut stays; each later cut becomes a moment of it (its time and its words), so H3
// keeps one continuous shot. Their framing and camera go: those were what made them cuts.
export function oneTake(cuts) {
  if (!cuts || cuts.length < 2) return (cuts || []).map((c) => ({ ...c, moments: (c.moments || []).map((m) => ({ ...m })) }));
  const all = [...(cuts[0].moments || []), ...cuts.slice(1).flatMap((c) => [{ at: Number(c.start), action: c.action || "" }, ...(c.moments || [])])]
    .filter((m) => String(m.action || "").trim())
    .map((m) => ({ at: Number(m.at), action: m.action }))
    .sort((a, b) => a.at - b.at);
  return [{ ...cuts[0], start: 0, moments: all }];
}

// Where a new moment goes: halfway through the cut's time after its last moment, on a half second.
export function nextMomentAt(cut, end) {
  const from = Math.max(Number(cut.start) || 0, ...(cut.moments || []).map((m) => Number(m.at) || 0));
  const t = Math.round(((from + Number(end)) / 2) * 2) / 2;
  return t > from && t < Number(end) ? t : null;
}

// The words a shot dialog sends: the same object Save the shot posts, so the preview reads exactly what would be saved.
// `purpose` (step 7b): why the shot is in the film; sent only when the dialog has the box, so an older caller sends none.
export function shotFields({ length, opens, sound, music, purpose, lines, narration, cuts, continuity }) {
  return {
    length_s: Number(length), opens, sound, music, ...(purpose !== undefined ? { purpose } : {}), lines, narration,
    cuts: cuts.map((c) => ({ start: c.start, size: c.size, angle: c.angle, camera: c.camera, subject: c.subject, action: c.action, look: c.look || "",
      moments: (c.moments || []).filter((m) => String(m.action || "").trim()).map((m) => ({ at: Number(m.at), action: m.action })) })),
    ...(continuity || {}),
  };
}

// The prompt H3 will read, in pieces: plain text, and a mark where H3 is told to cut the camera. The first-frame form
// says "[Shot 2] At 00:03.000, the camera cuts to"; the plain paragraphs say "Then, about 3 seconds in, the picture cuts
// to". The alignment line's "(from [Shot 1])" is not a cut, and neither is "[Shot 1]".
const CUT = /\[Shot (\d+)\] At (\d\d):(\d\d\.\d{3}), |Then, about (\d+(?:\.\d+)?) seconds in, (?=the picture cuts to)/g;
export function promptParts(text) {
  const s = String(text || ""), out = [];
  let last = 0, m;
  CUT.lastIndex = 0;
  while ((m = CUT.exec(s))) {
    if (m.index > last) out.push({ text: s.slice(last, m.index) });
    const at = m[1] ? Number(m[2]) * 60 + Number(m[3]) : Number(m[4]);
    out.push({ cut: true, at });
    last = m.index + (m[1] ? `[Shot ${m[1]}] `.length : 0);
  }
  if (last < s.length) out.push({ text: s.slice(last) });
  return out;
}
export const cutWord = (at) => `H3 will cut the camera here, at ${Number(at).toFixed(1).replace(/\.0$/, "")} s`;

// Sound and music with H3's labels taken out. A pasted block in the sound field ("overall_soundscape: rain ...
// non_diegetic_music: a flute") gives its music part to the music field when that is empty.
const LABELS = /\b(overall_soundscape|non_diegetic_music|integrated_multimodal_description|subject_definitions|retention_analysis|detailed_description|summary)\s*:|\[Shot \d+\]|\bAt \d\d:\d\d\.\d{3}\b|<\/?d>|<Picture \d+>/gi;
export const hasLabel = (s) => { LABELS.lastIndex = 0; const hit = LABELS.test(String(s || "")); LABELS.lastIndex = 0; return hit; };

// Tidy the fields (Phase 2, step 1, 2026-11-26): every box that can hold a label, as the server's one tidy does it
// (ads/shotcheck.tidy_fields); tests/fixtures/tidy_cases.json holds both to one table. A music line pasted into Sound goes
// to Music when Music is empty; else it is held for the owner to choose (Use it in Music, Leave it out), never dropped
// unsaid, and never with the words the old 400 limit cut mid-word: those are left out of it, and said. A box whose last
// words were cut gets no full stop after them, and is named. -> {fields, removed, moved, held, tail, notes}
export const FIELD_HOLDS = 400;
// a cut's Camera and How it looks (project.CAMERA_CHARS, CUT_LOOK_CHARS): counted like Sound and Music, never cut short
export const CAMERA_HOLDS = 200;
export const LOOK_HOLDS = 400;
const MUSIC_LABEL = /\bnon_diegetic_music\s*:\s*/i;
const ENDS = ".!?\"')";
const sayList = (w) => (w.length === 1 ? w[0] : `${w.slice(0, -1).join(", ")} and ${w[w.length - 1]}`);
const oneLine = (x) => String(x ?? "").split(/\s+/).filter(Boolean).join(" ");
const charCount = (x) => [...x].length;  // characters as the server counts them (code points), not UTF-16 units
export function stripLabels(text) {
  return oneLine(String(text ?? "").replace(LABELS, " ")).replace(/\s+([,.;:!?])/g, "$1").replace(/^[\s,.;:]+/, "").trim();
}
const finish = (x) => { const y = stripLabels(x).replace(/[\s.]+$/, ""); return y ? y + "." : ""; };
const lastStop = (t) => Math.max(t.lastIndexOf(". "), t.lastIndexOf("! "), t.lastIndexOf("? "));
function tailOf(text) {
  const t = oneLine(text);
  if (charCount(t) !== FIELD_HOLDS || ENDS.includes(t[t.length - 1])) return "";
  const at = lastStop(t);
  return (at >= 0 ? t.slice(at + 2) : t).split(" ").filter(Boolean).slice(-6).join(" ");
}
// the words up to their last whole sentence (the cut-off words left out) -> [words, true]; with no sentence end, as they are
function wholeOf(text) {
  const t = stripLabels(text), at = lastStop(t);
  return at >= 0 ? [finish(t.slice(0, at + 1)), true] : [t, false];
}
const isObj = (x) => !!x && typeof x === "object" && !Array.isArray(x);
export function tidyFields(f) {
  const out = JSON.parse(JSON.stringify(f || {}));
  const removed = [];
  let sound = String(f.sound ?? ""), music = String(f.music ?? "");
  let ts = tailOf(sound), tm = tailOf(music);
  const tail = ts || tm;
  if (hasLabel(sound)) removed.push("Sound");
  if (hasLabel(music)) removed.push("Music");
  let moved = false, held = "", heldCut = "", heldWhole = false;
  const m = MUSIC_LABEL.exec(sound);
  if (m) {
    const extra = sound.slice(m.index + m[0].length);
    sound = sound.slice(0, m.index);
    const cutOff = extra.trim() ? ts : "";  // the cut-off words end the music part, not Sound
    if (cutOff) ts = "";
    if (!extra.trim()) { /* nothing after the label */ }
    else if (!music.trim()) { music = extra; moved = true; tm = cutOff; }
    else if (cutOff) { [held, heldWhole] = wholeOf(extra); heldCut = cutOff; }
    else held = finish(extra);
  }
  out.sound = ts ? stripLabels(sound) : finish(sound);
  out.music = tm ? stripLabels(music) : finish(music);
  if (hasLabel(f.opens)) { out.opens = stripLabels(f.opens); removed.push("As the shot opens"); }
  (out.cuts || []).forEach((c, i) => {
    if (!isObj(c)) return;
    if (hasLabel(c.action)) { c.action = stripLabels(c.action); removed.push(`Cut ${i + 1}`); }
    if (hasLabel(c.look)) { c.look = stripLabels(c.look); removed.push(`Cut ${i + 1}, how it looks`); }  // How it looks (plan section 25, step 5a)
    (c.moments || []).forEach((x, k) => { if (isObj(x) && hasLabel(x.action)) { x.action = stripLabels(x.action); removed.push(`Cut ${i + 1}, moment ${k + 1}`); } });
  });
  const narr = out.narration || [];
  if (Array.isArray(narr) && narr.some((n) => hasLabel(n))) { out.narration = narr.map((n) => (hasLabel(n) ? stripLabels(n) : n)); removed.push("Narration"); }
  const notes = removed.length ? [`Removed the H3 labels from ${sayList(removed)}.`] : [];
  if (moved) notes.push("Sound also held a music line; it is now in Music.");
  if (held) notes.push(`Sound also held a music line: '${held}'`);
  if (heldCut) notes.push(heldWhole ? `Its last words were cut off ('${heldCut}') and are left out of it.` : `Its last words look cut off ('${heldCut}'): finish or remove them once it is in Music.`);
  for (const [box, t] of [["Sound", ts], ["Music", tm]]) if (t) notes.push(`The last words of ${box} look cut off ('${t}'): finish or remove them.`);
  return { fields: out, removed, moved, held, tail, notes };
}
// In the error state (the preview could not be read) the fields with labels are named beside Tidy the fields.
export function labelLine(labels) {
  const w = (labels || []).filter(Boolean);
  if (!w.length) return "";
  return w.length === 1 ? `${w[0]} holds an H3 label: Tidy the fields takes it out.` : `${sayList(w)} hold H3 labels: Tidy the fields takes them out.`;
}
// Sound and music with H3's labels taken out (tidyFields on those two).
export function tidy(sound, music) {
  const t = tidyFields({ sound, music }).fields;
  return { sound: t.sound, music: t.music };
}

// The count under Sound and Music: the browser no longer cuts a long paste silently; the server refuses over 400.
export function countLine(text, holds = FIELD_HOLDS) {
  const n = charCount(oneLine(text));
  return { text: n > holds ? `${n} of ${holds}: Save will refuse it until it is shorter` : `${n} of ${holds}`, over: n > holds };
}

// The length box, read as the server will read it: null when the browser holds bad input (its value then reads "") or
// the box is empty or not a number. A null length is never sent (Number("") is 0, and 0 would be refused for ever).
export function lengthOf(value, badInput) {
  if (badInput) return null;
  const s = String(value ?? "").trim();
  if (!s) return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

const READ_MARK = "The prompt below is the last one read, before this change.";
// What What H3 will read says while it reads: "reading" (sent), "error" (the server could not read these fields: the
// prompt shown stays, marked as the last one read), "bad_length" (nothing is sent).
export function readState(kind, error) {
  if (kind === "bad_length") return { line: "Type the length as a number, like 7.5", mark: READ_MARK, send: false };
  if (kind === "error") return { line: `Not read yet: ${error}`, mark: READ_MARK, send: true };
  return { line: "Reading...", mark: "", send: true };
}

// ---- which words are in force (Phase 1, 2026-11-26). The server answers it once (ads/shotruns.in_force): the source
// ("typed", "prompter" or "built"), the words, a label for each source and a plain reason for what is left out. These
// turn that answer into the line shown under the words: the run card, Edit the shot's What H3 will read and the
// Prompter's "The prompt now" all use them, so the three can never disagree.
const trim = (s) => String(s ?? "").trim();
function lead(f, source) {
  if (source === "typed") return `Your wording from ${(f.typed && f.typed.label) || "the last run"}. The engine gets this wording.`;
  if (source === "prompter") {
    const l = f.accepted && f.accepted.label;
    if (byHand(f.accepted)) return `${l || "Your wording, written by hand"}. The engine gets this wording.`;  // Write the prompt by hand (step 5b): yours, not the Prompter's
    return `Uses the prompt accepted in the Prompter${l ? ` (${l})` : ""}. The engine gets this wording.`;
  }
  return "Built by the app from this shot's fields.";
}
// A prompt written by hand in Edit the shot (Write the prompt by hand, plan section 25, step 5b): kept in the accepted
// prompt's slot with the source "hand", and named as your wording.
export const byHand = (acc) => !!acc && acc.source === "hand";
// Where the words in force come from, without the reason for what is left out.
export const leadLine = (f) => (f ? lead(f, f.source) : "");
// The one line about where the words in force come from, with the server's reason for what is not used.
export function sourceLine(f) {
  if (!f) return "";
  return [lead(f, f.source), f.why].filter(Boolean).join(" ");
}
// The line under a run card's box: the words in force, what runs when nothing typed is sent (`base`), the last run's
// typed wording brought back, or wording typed here.
export function boxLine(f, text) {
  if (!f) return "";
  const now = trim(text);
  if (now === trim(f.text)) return sourceLine(f);
  if (f.base && now === trim(f.base.text)) return lead(f, f.base.source);
  if (f.typed && now === trim(f.typed.text)) {
    return f.typed.current ? lead(f, "typed") : `Your wording from ${f.typed.label || "the last run"}. It was written for an earlier version of this shot. The engine gets this wording if you make it now.`;
  }
  return "Edited by you. The engine gets this wording.";
}

// ---- the run card shows the words (plan section 25, step 5b; decision 1). A shot's clip and still cards show the words
// in force, read only, under the same line Edit the shot says (sourceLine). Make sends back typed wording only when it is
// the words in force (wording typed on an earlier run that is still current): the server takes nothing else typed.
// -> {text, line, send}. With no in_force (a server from before Phase 1) the built words, and nothing typed is sent.
export const CHANGE_WORDS = "Change the words";
export const CHANGE_WORDS_TITLE = "Open Edit the shot: the words H3 reads are changed there, in the fields or written by hand";
export function cardWords(f, built) {
  if (!f) return { text: String(built ?? ""), line: lead({}, "built"), send: {} };
  return { text: String(f.text ?? ""), line: sourceLine(f), send: f.source === "typed" ? { prompt: f.text, ...(f.sha ? { built_sha: f.sha } : {}) } : {} };
}
// Write the prompt by hand (closed by default, decision 4): what its box starts from. The wording written by hand when
// it is the words in force, else the prompt the app builds from the fields.
export function handStart(f) {
  if (!f) return "";
  return f.source === "prompter" && byHand(f.accepted) && !f.accepted.stale ? String(f.text ?? "") : String(f.built ?? f.text ?? "");
}
// Inside Edit the shot the line says "above" and "below", not "in Edit the shot" (page review, nit 5).
export function hereLine(f) {
  return sourceLine(f).replace("Change the words in Edit the shot.", "Change the words in the fields above, or under Write the prompt by hand.")
    .replace("Write it again under Write the prompt by hand, in Edit the shot.", "Write it again under Write the prompt by hand, below.");
}
// The run card's box is shown only: its name says so (page review, nit 4).
export const CARD_SHOWN = "Read-only prompt · Edit with Change the words";
// The two Change the words in one inspector are told apart by their names (page review, nit 7).
export const changeWordsName = (kind) => `${CHANGE_WORDS} of the ${kind === "still" ? "still" : "clip"}`;
// What Use this as the prompt would stop using, said before it does (the reviews of 5b: step 2's rule, every change that
// would drop your words asks first, holds for this press too): the prompt accepted in the Prompter, or wording typed on
// an earlier run, when it is the words in force. "" when the words in force are the built prompt or your hand wording.
export function handReplaces(f) {
  if (!f) return "";
  if (f.source === "typed") return `This takes the place of your wording from ${(f.typed && f.typed.label) || "the last run"}, which H3 reads now. That wording stays with its run.`;
  if (f.source === "prompter" && f.accepted && !byHand(f.accepted)) {
    return `This takes the place of the prompt accepted in the Prompter (${f.accepted.label || "accepted earlier"}), which H3 reads now. It is kept with the shot: Undo my wording, here, brings it back.`;
  }
  return "";
}
export const HAND_GO = "Use it in place of those words";
// A prompt written by hand in force: Undo my wording takes it out and puts back the prompt kept before it (the Prompter's
// Undo, prompter/undo), or the built prompt when there was none. The wording is kept with the shot, marked undone, and
// Write the prompt by hand offers it back (handUndoneLine; the joint review of section 25).
export const HAND_UNDO = "Undo my wording";
export const HAND_UNDO_TITLE = "Take your wording out: H3 reads again what was in force before it, a kept prompt or the words built from the fields. Nothing is made.";
export const HAND_HELP = "For what the fields cannot hold. It is kept as your wording and H3 reads it in place of the built prompt until the shot is saved with other words: then Save asks first.";
// Your wording by hand that Undo my wording took out (the preview's hand_undone, ads/shotruns.hand_undone): said, with
// Start from it, which only fills the box. "" with none.
export const HAND_BACK = "Start from it";
export function handUndoneLine(u) {
  if (!u) return "";
  const day = dayOf(u.undone);
  return `${u.label || "Your wording, written by hand"}, was taken out by Undo my wording${day ? ` on ${day}` : ""}${u.stale ? ", and was written for an earlier version of this shot" : ""}. `
    + `It is kept here: ${HAND_BACK} puts it in the box, and H3 reads it only after Use this as the prompt.`;
}
export const HAND_DIRTY = "Save the shot first: a prompt written by hand is held against the shot as it is saved.";

// What a run card's box starts from, from the server's in_force: the words that run when nothing typed is sent (`base`),
// the last run's typed wording (`last`, for Use my wording from the last run), whether that wording is put in the box
// (only when it is the words in force), and whether the base is the accepted prompt. null with no answer.
export function boxOf(f) {
  if (!f) return null;
  return { base: f.base.text, last: f.typed ? f.typed.text : null, prefill: f.source === "typed", accepted: f.base.source === "prompter" };
}

// A run card read again (after Save the shot, a tick, a layout, Block this shot): what its box keeps. `was` and `now`:
// the in_force of the card before and of the card read again; `prompt`: what the box held (null: the words in force);
// `why`: "saved" (Save the shot) or anything else (the still's ticks or blocking). Wording typed for another build is
// never carried into the new card, whose build it would be sent with (F12): it is set aside (`held`), said (`note`), and
// a button puts it back to be read against the new words. Words the card itself had put in the box go quietly.
export const SAVED_NOTE = "The shot was saved, so the box shows the words H3 reads now. What you typed on this card was written for the shot as it was, so it is set aside: Put back what I typed brings it back, to read against these words.";
export const CHANGED_NOTE = "The still's prompt changed with the collage, the layout or the blocking, so the box shows the words in force now. What you typed was written for the prompt before, so it is set aside: Put back what I typed brings it back, to read against these words.";
export function reopenBox(was, now, prompt, why) {
  if (prompt == null || !now) return { prompt: prompt ?? null, held: null, note: "" };
  const t = trim(prompt);
  if (was && was.sha !== now.sha) {
    const filled = [was.text, was.base && was.base.text, was.typed && was.typed.text].some((x) => x != null && trim(x) === t);
    if (filled) return { prompt: null, held: null, note: "" };
    return { prompt: null, held: prompt, note: why === "saved" ? SAVED_NOTE : CHANGED_NOTE };
  }
  // wording put back from the last run, for fields that have changed since: the box goes back to the words in force (the button brings yours back)
  if (now.typed && !now.typed.current && t === trim(now.typed.text)) return { prompt: null, held: null, note: "" };
  return { prompt, held: null, note: "" };
}

// Save the shot's band (P4): the server refused to save because words the owner chose would stop being used, in this
// shot or in a later one the save changes (speaker ids are numbered across the film). Each line names its shot
// (Phase 2, step 2). -> null when there is nothing to ask. What happens to each kind is said for that kind: an accepted
// prompt stays in the Prompter; typed wording stays with its run.
export function saveBand(drops) {
  if (!Array.isArray(drops) || !drops.length) return null;
  return {
    lead: "Saving these changes means these words would stop being used:",
    lines: drops.map(dropLine),
    after: afterLine(drops),
    buttons: ["Save, and use the words from the fields", "Don't save"],
  };
}

// The help under "As the shot opens", by how the clip is made (the preview's mode, reads_opening and still_needed): a
// first-frame clip starts on the still and never reads the sentence (F17); a reference clip has no still and reads it
// itself; a carried clip starts on the frames of the clip before.
const OPENS_LEAD = "One sentence: what is seen at the very first moment, before anything moves.";
const OPENS_HELP = `${OPENS_LEAD} The still is made from it. Leave it empty and the still is made from the first cut.`;
export function opensNote(pv) {
  if (!pv || !pv.mode) return OPENS_HELP;
  if (pv.mode === "carry") return "This clip carries on from the clip before, so the opening is not read: it starts on that clip's last frames.";
  if (pv.reads_opening && !pv.still_needed) return `${OPENS_LEAD} This clip has no still of its own: the clip reads this sentence itself.`;
  if (pv.reads_opening) return `${OPENS_LEAD} The clip reads it, and the still is made from it. Leave it empty and the still is made from the first cut.`;
  if (pv.still_needed) return `${OPENS_LEAD} This clip starts on the still, so the clip does not read it: the still is made from it (What H3 will read, The still). Leave it empty and the still is made from the first cut.`;
  return `${OPENS_LEAD} This clip neither reads it nor has a still of its own, so it is not used for this shot.`;
}
// Does the opening reach only the still (a first-frame clip)? The Still tab says so.
export const opensOnStill = (pv) => !!(pv && pv.mode && pv.mode !== "carry" && !pv.reads_opening && pv.still_needed);
// The line after a press of Direct the words, by how the clip is made.
export function refineLine(pv) {
  const said = "The new words are in the boxes above, not saved yet. Read them under What H3 will read, then Save the shot.";
  return opensOnStill(pv) ? `${said} The opening shows on The still tab: this clip starts on the still.` : said;
}

// Direct the words (Phase A, part 2; plan section 25, step 5a): the AI's words go into the dialog's boxes, unsaved. Each
// cut takes what happens, how it looks and the camera the answer gives (an answer of words alone, from an older server,
// changes what happens only); a cut the app keeps word for word ("<name> speaks") comes back with its own words. The
// start, framing, angle, subject and moments of every cut stay as they are.
export function withWords(cuts, words) {
  const got = (words && Array.isArray(words.cuts)) ? words.cuts : [];
  if (got.length !== cuts.length) return cuts;
  const take = (w, k, was) => (typeof w[k] === "string" ? w[k] : was);
  return cuts.map((c, i) => {
    const w = typeof got[i] === "string" ? { action: got[i] } : (got[i] || {});
    return { ...c, moments: (c.moments || []).map((m) => ({ ...m })), action: take(w, "action", c.action), look: take(w, "look", c.look || ""), camera: take(w, "camera", c.camera) };
  });
}

// The boxes an answer changed, for the tape "New words, not saved": "opens", "sound", "music", "cut2.action",
// "cut2.look", "cut2.camera". Spaces alone are no change. `was` and `now`: {opens, sound, music, cuts: [{action, look, camera}]}.
export const NEW_WORDS = "New words, not saved";
export function changedBoxes(was, now) {
  const same = (a, b) => oneLine(a) === oneLine(b);
  const out = ["opens", "sound", "music"].filter((k) => !same((was || {})[k], (now || {})[k]));
  ((now || {}).cuts || []).forEach((c, i) => {
    const w = ((was || {}).cuts || [])[i] || {};
    for (const k of ["action", "look", "camera"]) if (!same(w[k], c[k])) out.push(`cut${i + 1}.${k}`);
  });
  return out;
}

// The line under each press of Direct the words: which AI writes and, for a paid model, what one press costs as the
// server counted it (settings_logic.priceWords; null while it is being counted). `why`: why one press cannot be counted
// now (no words yet, the count failed), said in place of the price. A cloud Direct reads the director skill.
export const PASS_NAME = { style: "Refine in the film's look", direct: "Direct the shot" };
const PASS_DOES = {
  style: "It rewrites what happens, how it looks, the opening, the sound and the music, and moves any camera words to Camera.",
  direct: "It writes what happens, how it looks and the camera of each cut, and may write the sound.",
};
export function passLine(step, cloud, cost, why) {
  const name = PASS_NAME[step] || PASS_NAME.style;
  if (!cloud) return `${name}: the local AI, free. ${PASS_DOES[step] || PASS_DOES.style}`;
  const each = why ? `one press cannot be counted now: ${String(why).replace(/\.$/, "")}` : cost === null ? "counting what one press sends" : `${cost || "price not known"} for one press`;
  const skill = step === "direct" && !why && cost !== null ? ", with the director skill and the craft digest" : "";
  return `${name}: ${cloud.name} (${cloud.provider_name}), paid from your account${skill}: ${each}.`;
}
// Under both presses: where the words go.
export const WORDS_GO = "The words come back into these boxes, marked; nothing is saved until you press Save the shot, and Cancel drops them.";

// Put the earlier words back: each cut takes back what happens, how it looks and the camera it had before the first unsaved
// answer (`was`, kept until Save, Put back or Cancel; a cut taken out since is taken out of `was` too). Its start, framing,
// angle and moments stay as the owner has them now (review of 5a).
export function putBack(cuts, was) {
  const w = (was && Array.isArray(was.cuts)) ? was.cuts : [];
  return cuts.map((c, i) => (w[i] ? { ...c, moments: (c.moments || []).map((m) => ({ ...m })), action: w[i].action, look: w[i].look || "", camera: w[i].camera } : c));
}

// A press that failed, said as a sentence, with what it left as it was.
export function pressError(message) {
  const t = String(message || "The AI did not answer").trim();
  const s = t[0].toUpperCase() + t.slice(1);
  return `${/[.!?]$/.test(s) ? s : s + "."} Nothing in the boxes changed.`;
}

// ---- Kept words (plan section 25, step 5c). The prompts accepted in the Prompter for a shot's clip and still, as saved
// (the preview's `kept`, ads/shotruns.kept_list), each named by its label and where it stands. Nothing is moved on load: a
// fresh one runs as before until Put its words in the boxes (the words, unsaved and marked, with every sentence the app
// writes taken out; Save asks before the kept prompt stops being used) or Use the fields instead (into the shot's earlier
// prompts; Undo brings it back). A still's text is shown, to copy. A stale one is shown as not used.
export const KEPT_HEAD = "Kept words";
export const KEPT_HELP = "Prompts written for this shot earlier, by Direct every shot or the Prompter. Each stays with the shot.";
export const KEPT_INTO = "Put its words in the boxes";
export const KEPT_INTO_TITLE = "Put this prompt's own words into What happens, Camera, Sound and Music, without the sentences the app writes itself. They are not saved until you press Save the shot.";
export const KEPT_ASIDE = "Use the fields instead";
export const KEPT_ASIDE_TITLE = "H3 reads the words built from the fields. This prompt goes into the shot's earlier prompts: Undo brings it back.";
export const KEPT_UNDO = "Undo";
export const KEPT_STILL = "A still's prompt is not put in the boxes: copy what you want from it into As the shot opens or a cut's words.";
export const KEPT_INTO_DONE = "Its words are in the boxes above, marked, not saved yet: the sentences the app writes itself were taken out. Read them under What H3 will read, then Save the shot. Save asks before the kept prompt stops being used.";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// "2026-11-27T09:05:00" -> "27 Nov"; "" when it cannot be read
export function dayOf(at) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(at || ""));
  return m && Number(m[2]) >= 1 && Number(m[2]) <= 12 ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}` : "";
}
export const keptTitle = (e) => `${e && e.kind === "still" ? "The still" : "The clip"}: ${(e && e.label) || "accepted earlier"}`;
export function keptState(e) {
  if (!e) return "";
  if (e.aside) {
    const day = dayOf(e.aside_at);
    // saved past it since (the page review of 5c): Undo would bring back words H3 does not read, so it is not offered
    return e.stale ? `Set aside${day ? ` on ${day}` : ""}, and the shot was saved since: it was written for an earlier version of this shot, so it would not be used. Its words are here to read and copy.`
      : `Set aside${day ? ` on ${day}` : ""}: H3 reads the words built from the fields. Undo brings it back.`;
  }
  if (e.used) return "H3 reads these words now, in place of the words built from the fields.";
  if (e.stale) return "Not used: it was written for an earlier version of this shot. Its words are here to read and copy.";
  return `Not used now.${e.why ? ` ${e.why}` : ""}`;
}
// What Use the fields instead did, from the page read again: wording typed on the last run, when it fits, is read before the
// built words once no kept prompt is in force (shotruns.in_force)
export function keptAsided(id, which, f) {
  if (f && f.source === "typed") return `${id}: the kept prompt for the ${which} is set aside. H3 reads your wording from ${(f.typed && f.typed.label) || "the last run"}.`;
  return `${id}: the ${which} uses the words built from its fields`;
}
// What Undo did, said from the page read again after it (the page review of 5c: never "used again" when it is not)
export function keptUndone(id, which, e) {
  if (e && e.used) return `${id}: the kept prompt for the ${which} is used again`;
  return `${id}: the kept prompt for the ${which} is back, but it is not used. ${keptState(e).replace(/^Not used now\. ?/, "")}`.trim();
}

// ---- Words from Direct every shot (plan section 25, step 6; decision 2). The line leaves each shot a draft of its words
// (the preview's `drafts`, ads/worddrafts.listed, newest first, each with its `label`: who directed it, with what, when and
// for about what). Nothing is used until the words are put in the boxes (marked, unsaved, as Direct the words' own answer)
// and the shot is saved: Save sends the draft's id, and the server marks it used. Set them aside keeps it, marked. A draft
// is never deleted. Direct it again is Direct the shot's own press, with its own line.
export const DRAFTS_HEAD = "Words from Direct every shot";
export const DRAFTS_HELP = "The words wait here. Nothing is used until you put them in the boxes and save the shot.";
export const DRAFT_INTO = "Put them in the boxes";
export const DRAFT_INTO_TITLE = "Put these words into What happens, How it looks, Camera and Sound. They are not saved until you press Save the shot.";
export const DRAFT_ASIDE = "Set them aside";
export const DRAFT_ASIDE_TITLE = "Keep these words with the shot without using them. Direct every shot does not ask for this shot again while the shot stays as it is.";
export const DRAFT_AGAIN = "Direct it again";
export const DRAFT_AGAIN_TITLE = "Direct the shot once more from the words in the boxes: a new request, at the price on the line below.";
export const DRAFT_INTO_DONE = "The words are in the boxes above, marked, not saved yet. Read them under What H3 will read, then Save the shot.";
// Set them aside on the very words that are in the boxes (page review I2): the earlier words come back, so the boxes and
// the row say the same thing
export const DRAFT_ASIDE_BACK = "Set aside: the earlier words are back in the boxes.";
// the note at the top of Edit the shot while words wait (page review N1): the drafts sit far down, under Direct the words
export const DRAFTS_NOTE = "Words from Direct every shot wait for you under Direct the words. Nothing is used until you put them in.";
export const DRAFTS_SHOW = "Show them";
// whether any draft can still be put in (the help line is said only then: page review N3)
export const draftsOpen = (list) => (list || []).some((d) => d && d.into);
export const draftsWaiting = (list) => (list || []).some((d) => d && d.status === "waiting");
export function draftState(d) {
  if (!d) return "";
  const day = dayOf(d.aside_at);
  switch (d.status) {
    case "waiting": return "Waiting for you. Nothing is used until you put them in.";
    case "set_aside": return `Set aside${day ? ` on ${day}` : ""}. They stay with the shot; you can still put them in.`;
    case "used": return "Put in and saved: the shot's words came from these.";
    case "earlier": return "Written for an earlier version of this shot, so they are not offered. They are here to read and copy.";
    case "unusable": return `The answer could not be used: ${String(d.why || "no reason was kept").replace(/\.$/, "")}. It was paid for and is kept with the shot.`;
    default: return "";
  }
}
// A draft's words as plain lines, for its read-only box
export function draftText(words) {
  if (!words || !Array.isArray(words.cuts)) return "";
  const end = (t) => { const x = oneLine(t); return x && !/[.!?]$/.test(x) ? `${x}.` : x; };
  const cuts = words.cuts.map((c, i) => [`Cut ${i + 1}: ${end(c.action)}`, oneLine(c.look) ? `How it looks: ${end(c.look)}` : "", oneLine(c.camera) ? `Camera: ${end(c.camera)}` : ""].filter(Boolean).join(" "));
  return [...cuts, oneLine(words.sound) ? `Sound: ${end(words.sound)}` : ""].filter(Boolean).join("\n");
}
