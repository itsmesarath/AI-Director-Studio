// Character sheet, six panels (H3 reference), with no page in it (tested with node --test). One still picture of a person
// or a thing from MiniMax H3's reference model (ads/refsheet.py): two rows of three panels, a version of the same sheet
// as the three-view sheet. The panels, the size, the steps and the confirm word come from the server's card: the page
// keeps no list of its own. Nothing here starts a run.

// The button's words, in the folder beside Make the three-view sheet.
export const CHARSHEET_LABEL = "Character sheet, six panels (H3 reference)";

// The query for the card: the person or thing and the quality.
export function charsheetQuery(name, id, quality) {
  return new URLSearchParams({ name, id, quality: quality || "fast" });
}

// The qualities the card offers, as [word, label]: Fast first when it is there.
export function qualityChoices(card) {
  return (card && Array.isArray(card.qualities) ? card.qualities : []).map((q) => [q[0], q[0] === "fast" ? "Fast" : q[0] === "full" ? "Full" : q[1]]);
}

// The quality to ask the card for: the one chosen when it is offered, else the first offered (a computer without the
// turbo LoRA offers Full only), else the one chosen (a card that offers none says why it is blocked).
export function offeredQuality(card, chosen) {
  const qs = qualityChoices(card).map((q) => q[0]);
  return !qs.length || qs.includes(chosen) ? chosen : qs[0];
}

// The Size row: "2016 x 1152, one still picture, 50 steps" (H3's wide shape, which it calls 16:9).
export function sizeText(card) {
  if (!card || !card.width || !card.height) return "";
  return `${card.width} x ${card.height}, one still picture` + (card.steps ? `, ${card.steps} steps` : "");
}

// The Panels row: the six panels, one after another.
export function panelsText(card) {
  const ps = (card && card.panels) || [];
  return ps.length ? ps.join(". ") + "." : "";
}

// What the dialog says when the folder has a sheet already.
export function existsText(card) {
  return card && card.exists ? "This folder has a sheet: the six-panel sheet is added to it as a new draft version, beside the ones there." : "";
}

// Whether a sheet's version is a six-panel one made here: its provenance says so (refsheet.MADE).
export const isSixPanel = (v) => !!(v && v.provenance && v.provenance.recipe === "charsheet");

// A person or thing of its own (not a version in a folder) has the button.
export const canCharsheet = (it) => !!it && (it.kind === "person" || it.kind === "object") && !it.base;
