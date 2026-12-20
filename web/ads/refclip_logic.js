// AI Director Studio: a clip from reference pictures (MiniMax H3 Ref2VA), the shot page's words for it. Pure (no DOM),
// tested with node --test (tests/js/ads_refclip.test.mjs). The server decides everything (links.from_refs, the run card);
// these only say it.

// What a shot's clip is made from. The still is the default; a shot that carries on from the clip before starts on that
// clip's last frames whatever this says (links.from_refs).
export const CLIP_FROM = [["still", "From the still"], ["references", "From references"], ["still_refs", "From references, opening on the still"]];
export const CLIP_FROM_HELP = "LTX-2.5 starts from the approved still or uses text if none is approved. H3 only — From references: no still. The place, each person and each thing go in as pictures, and the engine places everyone itself. The framing can differ from the plan. "
  + "Opening on the still: the approved still is the first frame and everyone starts where it shows them; each look comes from its own picture. A thing that changed since the still opens as the still shows it; make the still again to have it right from the first frame.";
// The fourth choice, from the second shot on (links.opens_on_prev): the last frame of the shot before's kept take that
// plays in the Cut is the first frame. Its words name that shot.
export const clipFromChoices = (before) => before ? CLIP_FROM.concat([["prev_refs", `From references, opening on the last frame of ${before}`]]) : CLIP_FROM;
export const PREV_HELP = "Opening on the last frame of the shot before: the frame where the Cut ends that shot's kept take is the first frame, so everyone starts where it left them. "
  + "This shot's own still is not used. A new kept take or a new trim of the shot before marks this clip to redo.";
// The film setting (settings.open_prev): every shot after the first that has not chosen otherwise opens on the last frame of the one before.
export const OPEN_PREV_LABEL = "Every shot opens on the last frame of the one before";
export const OPEN_PREV_HELP = "A film setting, off unless you turn it on. Shots that chose another start keep it. A new scene usually starts fresh: choose From the still for its first shot.";
export const PREV_TOAST = (id, before) => `${id}: the clip opens on the last frame of ${before}, with reference pictures`;
// A clip that opens on its still is always written as plain paragraphs (compile.clip_prompt), so its card shows no form choice.
export const showsRefForm = (card) => !!card && card.clip_from === "references";
export const OPENING_FORM_NOTE = "A clip that opens on its still is always written as plain paragraphs.";
// the film's frame-rate words, offered as an example: H3 makes every clip at 24 frames a second, so held drawings are asked for in words
export const RATE_EXAMPLE = "animated on twos, about 12 drawings a second";

// How the film's reference clips are worded (settings.ref_form; project.ref_form): plain paragraphs is the default.
export const REF_FORMS = [["plain", "Plain paragraphs"], ["sections", "MiniMax sections"]];
export const REF_FORM_HELP = "Plain paragraphs: the pictures by number, the shot, the framing on the place's picture, where each one is and faces, how they move, what happens, the camera last. MiniMax sections: the six named fields, which the Prompter can refine.";

// `starts`: what the server says the shot is set to start from, the film's setting counted (api.states starts; links.clip_from).
export const startsFrom = (sh, starts) => (["still", "references", "still_refs", "prev_refs"].includes(starts) ? starts
  : sh && (sh.clip_from === "references" || sh.clip_from === "still_refs") ? sh.clip_from : "still");

// The clip's engine, as the run card says it.
export function engineWord(card) {
  if (!card) return "";
  if (card.segments) return "LTX-2.5 · "+(card.segments.length>1?"Multi-shot":card.clip_from==="text"?"Text to video":"Image to video");
  if (card.profile?.hd) return "pi-H3 + Real-ESRGAN";
  if (card.carry) return "MiniMax H3, carried on";
  if (card.clip_from === "still_refs") return "MiniMax H3, from reference pictures, opening on the still";
  if (card.clip_from === "prev_refs") return `MiniMax H3, from reference pictures, opening on the last frame of ${(card.open_prev && card.open_prev.shot) || "the shot before"}`;
  return card.clip_from === "references" ? "MiniMax H3, from reference pictures" : "MiniMax H3, first frame";
}

// What each reference picture is for, in plain words.
function roleWord(r) {
  if (!r.file) return "Not approved yet";
  if (r.role === "still" && r.from_prev) return `The first frame: take ${r.from_prev.take}'s frame ${r.from_prev.frame}, where the Cut ends ${r.from_prev.shot}. The clip opens exactly on it` +
    (r.pending ? ". It is cut out of the take when you press Make the clip" : "");
  if (r.role === "still") return "The first frame: the clip opens exactly on it";
  if (r.role === "place") return r.crop ? "The place, cut to this shot's frame: the background" : r.moved ? "The place, from a moved camera: the background" : "The place: the background";
  if (r.sheet === "person") return "Three-view sheet: the face and costume close, from the front and from behind";
  if (r.sheet === "thing") return "Three-view sheet: its shape and colours in three-quarter view, from the front and from behind";
  if (r.role === "person") return "Kept exactly: the face, proportions and costume";
  return "Its look; where it is and its state come from the words";
}

// The run card's rows: "Picture 1: Flat Rooftop, dusk v2", in the order the engine is given them.
export function refRows(card) {
  return ((card && card.refs) || []).map((r) => ({ k: r.k, file: (!r.pending && r.file) || null, label: `Picture ${r.k}: ${r.name}${r.n ? ` v${r.n}` : ""}`, meta: roleWord(r) }));
}

// Can the clip card be opened? With an approved still (or one to redo), with takes already, or when the shot is made
// from reference pictures (the card then says which pictures still need approving).
export function canClip(st, sh, takes, starts) {
  return !!st && (st.state === "approved" || st.state === "needs_redoing" || takes > 0 || ["references", "prev_refs"].includes(startsFrom(sh, starts)));
}

// The still section's words for a shot that needs no still of its own.
export function noStillWord(st, before, joinWord) {
  if (st && st.refs) return "This shot's clip is made from reference pictures, so it has no still of its own. To make it from a still, choose From the still under Clip.";
  if (st && st.prev) return `This shot's clip opens on the last frame of ${st.prev}'s kept take, so it needs no still of its own. To make it from a still, choose From the still under Clip.`;
  return `This shot carries on from ${before}'s clip (${joinWord || "its motion"}). It starts on that clip's last frames, so it has no still of its own.`;
}
