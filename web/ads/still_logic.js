// A still's run card, with no page in it (tested with node --test): when the card leads to Blocking, when it offers the
// collage tick, and what it lists as the pictures the engine is given. Nothing here starts a run or saves anything.

// The server's line (compile.BLOCK_FIRST) for a still at MWS, MS or MCU with people and a place and no blocking: the place's
// whole picture would come back whole, or be redrawn (The Red Kite, M5, M7, M8). The card's "Block this shot" keys on it.
const BLOCK_FIRST = /Block this shot first \(Blocking\)/;
export const asksToBlock = (warnings) => (warnings || []).some((w) => BLOCK_FIRST.test(String(w)));

// The collage tick is offered on a blocked still whose blocking cuts a frame from the place's picture: a close frame has
// no place picture, and the server makes such a still as usual (compile._blocked_still).
export const collageOffered = (blocking) => !!(blocking && Array.isArray(blocking.frame) && blocking.frame.length === 4);

// The query for the still's card and its check: collage=1 only when the tick is on; layout=n when the still is painted
// from the shot's layout n (Paint from the layout). Never both: the server refuses that, and exclusive() keeps it so.
export function stillQuery(fields, collage, layout) {
  const q = new URLSearchParams(fields);
  if (collage) q.set("collage", "1");
  else if (layout != null && layout !== "") q.set("layout", String(layout));
  return q;
}

// ---------------------------------------------------------------- Draw the layout
// A layout is offered on a blocked still whose blocking cuts a frame from the place's picture and gives at least one
// person a box: the layout puts people in the place (compile.layout_plan refuses the rest in its own words).
export function layoutOffered(blocking, library) {
  if (!collageOffered(blocking)) return false;
  const lib = library || {};
  return Object.keys(blocking.boxes || {}).some((id) => (lib[id] || {}).kind === "person");
}

// Which layout the still is painted from: the one picked when it still fits the shot, else the newest that fits, else
// none. `layouts` come newest first, each with `stale` (a sentence, or null) from the server.
export function layoutChoice(layouts, picked) {
  const ok = (layouts || []).filter((v) => v && !v.stale);
  return ok.find((v) => v.n === picked) || ok[0] || null;
}

// The collage and the layout are each a Picture 1: ticking one clears the other. -> { collage, layout }
export function exclusive(state, which, on) {
  const s = { collage: !!(state && state.collage), layout: !!(state && state.layout) };
  s[which] = !!on;
  if (on) s[which === "collage" ? "layout" : "collage"] = false;
  return s;
}

// The Draw the layout button's word: the first, or another.
export const drawWord = (layouts) => ((layouts || []).length ? "Draw another layout" : "Draw the layout");

// The licence row of the layout's card: an engine whose licence is not open is on only by the owner's statement.
export function layoutLicence(engine) {
  if (!engine) return "";
  const lic = engine.licence || "not stated";
  return engine.badge === "red" && engine.usable ? `${lic}: on by the owner's statement` : lic;
}

// The server's sentence (compile.MOVED_PLACE) for a shot whose place is a view made by Move the camera. Shown in the
// Blocking dialog; the still's card has it among the plan's warnings.
export const MOVED_PLACE = "This picture of the place was taken from a moved camera (low, high or close): the sizes Blocking proposes assume a camera at standing height. Check the preview.";
export function movedPlace(project, shotId) {
  const p = project || {}, sh = (p.shots || {})[shotId] || {}, lib = p.library || {};
  const u = (sh.uses || []).find((x) => x && x.role === "place" && lib[x.item]);
  const cam = u ? lib[u.item].camera : null;
  return cam && typeof cam === "object" && cam.move ? MOVED_PLACE : "";
}

// The pictures the engine is given, in order. With the collage, Picture 1 is Blocking's collage, then each boxed person's
// own picture, then each thing that has no box (one held by someone in the frame) as it is (blocking.render); the plan's
// inputs still list every item, so a boxed thing, pasted into the collage, is not counted as a picture here.
// -> [{ collage: true } | { layout, label } | { input, label? }]
export function stillPictures(plan) {
  const inputs = (plan && plan.inputs) || [];
  // painted from a layout: Picture 1 is the layout, then the plan's inputs as the server kept them, under its labels
  if (plan && plan.layout) return [{ layout: plan.layout, label: (plan.pictures || [])[0] || `Layout ${plan.layout.n} (composition reference)` },
    ...inputs.map((i, k) => ({ input: i, label: (plan.pictures || [])[k + 1] || null }))];
  if (!(plan && plan.collage)) return [...inputs.map((i) => ({ input: i })),
    ...(plan?.support||[]).map(input=>({input,label:input.detail_of?"Footwear from picture "+input.detail_of:"Full design for picture "+input.owner_of}))];
  return [{ collage: true }, ...inputs.filter((i) => i.kind === "person" && i.box).map((i) => ({ input: i })),
    ...inputs.filter((i) => i.kind === "object" && !i.box && !i.crop).map((i) => ({ input: i })),
    ...(plan.anchor ? [{input:plan.anchor, label:"Continuity · "+plan.anchor.id}] : []),
    ...(plan.support||[]).map(input=>({input}))];
}

// What the Blocking dialog says after a proposal: the server's notes on what it guessed (never saved), as they came.
export const proposalNotes = (answer) => ((answer && Array.isArray(answer.notes)) ? answer.notes.filter((n) => typeof n === "string" && n.trim()) : []);
