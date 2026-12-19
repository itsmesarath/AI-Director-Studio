// AI Director Studio: the film's picture size. Pictures are made at the full size, the size the engine is made for,
// unless the film is set to drafts. One tick box, shown where pictures are planned. It changes a setting only.
import { h } from "./ui.js";

// The film setting for three-view sheets (settings.sheets, on unless turned off): Make all lists each person's and thing's
// sheet after its design, and the Next list points to it. It changes a setting only; the sheet's own press works either way.
export function sheetsTick(ctx, done, quiet = false) {
  const { S, post, reload } = ctx;
  const p = S.data.project || {}, on = (p.settings || {}).sheets !== false;
  return h("label", { cls: "ads-tick" },
    h("input", { type: "checkbox", checked: on, "aria-label": "Make a three-view sheet for every person and thing", onchange: async (e) => {
      const want = e.target.checked;
      try {
        await post("/ads/api/project/sheets", { name: S.name, on: want });
        if (quiet) p.settings = { ...(p.settings || {}), sheets: want ? undefined : false }; else await reload();
        if (done) done(null, want ? "Make all now makes a three-view sheet after each person's and thing's picture." : "Three-view sheets are now made only when you press for one.");
      } catch (err) { e.target.checked = !want; if (done) done(err); }
    } }),
    h("span", { cls: "t-body" }, "Make a three-view sheet for every person and thing",
      h("span", { cls: "t-meta", style: { display: "block" } },
        "A close view, the front and the back on one sheet, made from the approved picture. Make all lists each sheet right after its picture, and clips made from reference pictures use an approved sheet. Stills keep the single picture. Untick it to make a sheet only when you press for one.")));
}

// done(error, said) is told what happened. quiet: do not reload the page (a dialog with unsaved words stays as it is).
export function sizeTick(ctx, done, quiet = false) {
  const { S, post, reload } = ctx;
  const pic = S.data.picture || {};
  const d = (pic.draft || [768, 1344]).join(" x "), f = (pic.full || [1536, 2688]).join(" x ");
  return h("label", { cls: "ads-tick" },
    h("input", { type: "checkbox", checked: pic.mode === "draft", "aria-label": "Make pictures at the draft size", onchange: async (e) => {
      const draft = e.target.checked;
      try {
        await post("/ads/api/project/picture_size", { name: S.name, size: draft ? "draft" : "full" });
        if (quiet) S.data.picture = { ...pic, mode: draft ? "draft" : "full" }; else await reload();
        if (done) done(null, draft ? `Pictures are now made at the draft size, ${d}.` : `Pictures are now made at the full size, ${f}.`);
      } catch (err) { e.target.checked = !draft; if (done) done(err); }
    } }),
    h("span", { cls: "t-body" }, `Make pictures at the draft size (${d})`,
      h("span", { cls: "t-meta", style: { display: "block" } },
        `Unticked, pictures are made at ${f}, the size the engine is made for: clean faces and fine detail, and about half as long again to make. Tick it to try things out quickly. For every picture of this film made from now on.`)));
}
