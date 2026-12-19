// Sizes: the sums for the line-up, with no page in them (tested with node --test).

export function cmWord(cm) {
  if (cm == null) return "no size";
  if (cm < 1) return `${Math.round(cm * 10)} mm`;
  return cm < 10 ? `${Number(cm.toFixed(1))} cm` : `${Math.round(cm)} cm`;
}

// The bars of the line-up: each thing's height in pixels, true to the others, with `top` pixels for the tallest.
// A thing too small to draw at that scale gets two pixels, so it is still there to see.
export function bars(rows, top) {
  const sized = rows.filter((r) => r.cm);
  const max = Math.max(0, ...sized.map((r) => r.cm));
  return sized.map((r) => ({ id: r.id, name: r.name, kind: r.kind, cm: r.cm, guess: r.source === "guessed", px: Math.max(2, Math.round((r.cm / max) * top)) }));
}

// The label of the Library's button: how many sizes there are to look at.
export function sizesLabel(sizes) {
  const n = ((sizes || {}).checks || []).length;
  return n ? `Sizes (${n})` : "Sizes";
}
