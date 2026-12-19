// What a key means in the Studio, with no page in it (tested with node --test).
//   k   the key: { key, ctrl, meta, alt, typing (the target is a field), onButton (the target is a button),
//         inSheet (the target is in review mode's score sheet) }
//   st  the page: { view, tab, page, menu, drawer, dialog, dialogs (how many are open), prompter, reviewing, reviewKeys: [...], cutKeys: [...] }
// -> { do, ... } or null. The page does what it says; this never touches the page.
export function keyAction(k, st) {
  if (k.ctrl || k.meta || k.alt) return null;
  if (k.key === "Escape") {  // closes what is on top, one layer at a time, wherever the focus is
    // a dialog over another (the band that asks before a change, over the dialog that made it): the top one only, so the
    // one under it keeps what was typed in it
    if (st.dialogs > 1) return { do: "closeTop" };
    if (st.menu || st.drawer || st.dialog) return { do: "closeLayers" };
    if (st.prompter) return { do: "closePrompter" };
    if (st.reviewing) return { do: "leaveReview" };
    return null;
  }
  // a letter typed into a field is text; and while a dialog is open, only Escape is a hotkey
  if (k.typing || st.dialog) return null;
  const key = String(k.key || "").toLowerCase();
  if (st.reviewing && (st.reviewKeys || []).includes(key)) return { do: "reviewKey", key };
  // the score sheet's buttons are marked 1 to 5: a digit pressed there does not leave review for another step
  if (st.reviewing && k.inSheet && /^[0-9]$/.test(key)) return null;
  if (st.view === "app" && st.tab === "cut" && !st.page && !st.drawer && (st.cutKeys || []).includes(key) && !k.onButton) return { do: "cutKey", key };
  if (st.view === "app") {
    if (key === "r" && st.tab === "board") return { do: "review" };
    if (key.length === 1 && "12345".includes(key)) return { do: "tab", n: Number(key) };
    if (key === "n") return { do: "next" };
    if (key === "q") return { do: "runs" };
    if (key === "[") return { do: "inspector" };
  }
  if (k.key === "?") return { do: "keys" };
  return null;
}

// Whether a key pressed while the Studio is open must be kept from the page underneath (ComfyUI's own shortcuts:
// Ctrl+Enter queues its graph). The Studio covers the whole page, so every key pressed outside it is stopped where it
// enters; keys pressed inside it are stopped where they leave it.
export const stopsAtTheDoor = (studioOpen, targetInside) => !!studioOpen && !targetInside;
