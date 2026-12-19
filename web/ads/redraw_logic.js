// Keeping your place across a redraw: which control on the new page is the one you were in on the old one.
// No page in it (tested with node --test). A control is known by its tag and its name; names are not always unique
// (two sound lanes from files with the same name), so among equals it is the same one counted from the top.

// list: [{tag, name}] in page order; i: the index of the control in focus. -> {tag, name, nth} or null
export function describe(list, i) {
  const c = list[i];
  if (!c || !c.name) return null;
  let nth = 0;
  for (let j = 0; j < i; j++) if (list[j].tag === c.tag && list[j].name === c.name) nth++;
  return { tag: c.tag, name: c.name, nth };
}

// list: the new page's controls; want: what describe() gave before the redraw. -> index in list, or -1
export function findSame(list, want) {
  if (!want) return -1;
  let nth = 0;
  for (let j = 0; j < list.length; j++) {
    if (list[j].tag !== want.tag || list[j].name !== want.name) continue;
    if (nth === want.nth) return j;
    nth++;
  }
  return -1;
}

// Whether what was typed goes back into the redrawn field. Only text you typed and the page has not taken yet:
// the old field was changed since it was drawn (`typed`), and the new one does not show the same text.
// A password is never carried over.
export function putBack(old, now) {
  if (!old || old.value == null || old.secret || now.secret) return false;
  if (old.kind === "select" || old.kind === "checkbox" || old.kind === "radio" || old.kind === "file") return false;
  return !!old.typed && old.value !== now.value;
}
