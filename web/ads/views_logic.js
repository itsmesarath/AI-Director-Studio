// Views of this place, with no page in it (tested with node --test). One MiniMax H3 reference clip goes half way round a
// place and is cut into four draft views (ads/placeviews.py; the view test of 2026-11-24). The angles, the length and
// the confirm word come from the server's card: the page keeps no list of its own. Nothing here starts a run.

// Which way the camera goes round: the server's words, as the dialog offers them.
export const SIDES = [["right", "To the right"], ["left", "To the left"]];

// The query for the card: the place, the side and the quality.
export function viewsQuery(name, id, side, quality) {
  return new URLSearchParams({ name, id, side: side || "right", quality: quality || "preview" });
}

// The qualities the card offers, as [word, label]; Preview first when it is there.
export function qualityChoices(card) {
  return (card && Array.isArray(card.qualities) ? card.qualities : []).map((q) => [q[0], q[0] === "final" ? "Final" : q[0] === "preview" ? "Preview" : q[1]]);
}

// The quality to ask the card for: the one chosen when the card offers it, else the first it offers (a computer without
// the turbo LoRA offers Final only), else the one chosen (a card that offers none says why it is blocked).
export function offeredQuality(card, chosen) {
  const qs = qualityChoices(card).map((q) => q[0]);
  return !qs.length || qs.includes(chosen) ? chosen : qs[0];
}

// The Length row: "10.1 s (243 frames), one clip".
export function lengthText(card) {
  if (!card || !card.frames) return "";
  return `${card.seconds} s (${card.frames} frames), one clip`;
}

// The Views row: each angle's label, one after another.
export function anglesText(card) {
  return ((card && card.angles) || []).map((a) => a.label).join(". ") + ((card && card.angles && card.angles.length) ? "." : "");
}

// What the dialog says of the views this place already has on that side.
export function existsText(card) {
  const ex = (card && card.exists) || [];
  if (!ex.length) return "";
  return `This place has ${ex.length} of these view${ex.length === 1 ? "" : "s"} already: a new draft of each will be added beside ${ex.length === 1 ? "it" : "them"}.`;
}

// An item that is one of a place's orbit views (camera.orbit), cut out of a Views of this place clip.
export const isOrbit = (it) => !!(it && it.base && it.camera && it.camera.orbit);

// The note an orbit view shows in its folder.
export function orbitNote(it, placeName) {
  const o = (it && it.camera && it.camera.orbit) || {};
  return `Cut from a Views of this place clip, about ${o.deg} degrees round to the ${o.side}. A new draft of it comes from a new clip: open ${placeName} and press Views of this place.`;
}
