// Move the camera, with no page in it (tested with node --test). The words offered come from the server's one table
// (placeset.MOVE_LABELS, sent as card.choices): the page keeps no word list of its own. Nothing here starts a run.

// What the dialog opens on: the first direction offered, eye level, medium. A value the card does not offer is not used.
export function pickDefault(choices) {
  const c = choices || {};
  const has = (list, w) => (list || []).some((x) => x[0] === w);
  const first = (list) => ((list || [])[0] || [])[0] || "";
  return {
    direction: first(c.directions),
    height: has(c.heights, "eye-level") ? "eye-level" : first(c.heights),
    distance: has(c.distances, "medium shot") ? "medium shot" : first(c.distances),
  };
}

// The query for the card: the place and the three words.
export function moveQuery(name, id, move) {
  return new URLSearchParams({ name, id, direction: move.direction || "", height: move.height || "", distance: move.distance || "" });
}

// The Size row: the size the model works at, what cover-scale trims from the place's picture, and that the view keeps it.
export function sizeText(card) {
  if (!card || !Array.isArray(card.size)) return "";
  const [W, H] = card.size, [pw, ph] = Array.isArray(card.place_size) ? card.place_size : [null, null];
  const cut = card.cut_share != null ? Math.round(Number(card.cut_share) * 100) : 0;
  const sides = pw && ph && pw / ph > W / H ? "left and right" : "top and bottom";
  return `Comes back at ${W} x ${H}, the size this model works at` + (cut >= 1 ? `, about ${cut}% trimmed ${sides} to fit` : "") + "." +
    (pw && ph ? ` The place's picture is ${pw} x ${ph}.` : "") +
    " This view is kept at its own size, as a draft; a still made from it is painted at full size.";
}

// The Time row.
export function minutesText(m) {
  if (m == null) return "Not known yet";
  return m < 1 ? `About ${Math.max(1, Math.round(m * 60))} s` : `About ${Math.round(m)} min`;
}

// The Move the camera button is for a place's own picture: not for a person or a thing, and not for one of its views.
export const canMove = (it) => !!it && it.kind === "place" && !it.base;
