// AI Director Studio: review with the craft's eyes (plan section 25, step 8). Two folds under a take's notes in review mode:
// Look for (what the take's check cannot measure) and the scene's score sheet (ten lines, 1 to 5, the skill's pass rule),
// kept as a dated note by its own press. Both are page text from digest D4 (GET review/craft), sent to no model; a score
// keeps, rejects, saves and starts nothing. The folds are painted where they stand, so the take that plays goes on playing.
import { h, btn, field } from "./ui.js";
import { ADVICE, verdict, verdictWords, anchorWords, sheetBody, pastLine, sceneOf, lookOpen, draftKey } from "./review_logic.js";

// What stays from take to take and shot to shot: which folds are open, D4 once it is read, and each scene's sheet as scored
// so far (not sent until Keep this sheet), held by film and scene (draftKey).
const state = { folds: {}, craft: null, asking: null, drafts: {} };

export function craftFolds(ctx, sid) {
  const { S, get, post, toast } = ctx;
  const box = h("div", { cls: "craft" });
  const load = () => {
    if (state.craft || state.asking) return;
    state.asking = get("/ads/api/review/craft").then((j) => { state.craft = { intro: j.intro, after: j.after, look_for: j.look_for, sheet: j.sheet }; })
      .catch((e) => toast(e.message, "bad")).finally(() => { state.asking = null; if (box.isConnected) paint(); });
  };
  const fold = (which, label) => {
    const open = lookOpen(state.folds, which);
    const b = btn(label, { quiet: true, icon: open ? "down" : "chev", onclick: () => { state.folds[which] = !open; paint(); } });
    b.setAttribute("aria-expanded", String(open));
    return b;
  };
  const reading = () => { load(); return h("p", { cls: "t-meta" }, "Reading..."); };

  const lookPart = () => {
    const head = fold("look", "Look for");
    if (!lookOpen(state.folds, "look")) return h("div", { cls: "lookfor" }, head);
    const c = state.craft;
    if (!c) return h("div", { cls: "lookfor" }, head, reading());
    return h("div", { cls: "lookfor" }, head, h("p", { cls: "t-meta" }, c.intro),
      h("ul", { cls: "ads-list" }, c.look_for.map((x) => h("li", { "data-look": x.id }, h("span", {}, h("strong", {}, `${x.label}: `), x.text)))),
      h("p", { cls: "t-meta" }, c.after));
  };

  const sheetPart = () => {
    const p = S.data.project, sc = sceneOf(p, sid);
    if (!sc) return null;
    const head = fold("sheet", `Score scene ${sc.id}`);
    if (!lookOpen(state.folds, "sheet")) return h("div", { cls: "sheetfold" }, head);
    const c = state.craft;
    if (!c) return h("div", { cls: "sheetfold" }, head, reading());
    const sheet = c.sheet, dk = draftKey(S.name, sc), d = state.drafts[dk] || (state.drafts[dk] = { scores: {}, fixes: {}, note: "" });
    const v = verdict(sheet, d.scores);
    const rows = sheet.lines.map((l) => h("div", { cls: "score", "data-line": l.id },
      h("p", { cls: "t-body" }, l.area),
      h("div", { cls: "marks", role: "group", "aria-label": `${l.area}, from 1 to 5` }, [1, 2, 3, 4, 5].map((n) => h("button", {
        cls: "ads-chip", type: "button", "aria-pressed": String(d.scores[l.id] === n), title: anchorWords(l, n),
        onclick: () => { if (d.scores[l.id] === n) delete d.scores[l.id]; else d.scores[l.id] = n; paint(); } }, String(n)))),
      h("p", { cls: "t-meta" }, anchorWords(l, d.scores[l.id] ?? null))));
    const fixes = v.done ? v.weakest.map((id) => {
      const l = sheet.lines.find((x) => x.id === id);
      const input = h("input", { cls: "fix", type: "text", maxlength: 200, value: d.fixes[id] || "", "aria-label": `One fix for ${l.area}` });
      input.addEventListener("input", () => { d.fixes[id] = input.value; });
      return field(`One fix for ${l.area} (${d.scores[id]})`, input);
    }) : [];
    const note = h("textarea", { cls: "note", rows: 2, maxlength: 400, "aria-label": "A note on this scene" }, d.note || "");
    note.addEventListener("input", () => { d.note = note.value; });
    const keep = btn("Keep this sheet", { disabled: !v.done, onclick: async () => {
      keep.disabled = true;
      try {
        const j = await post("/ads/api/scene/score", sheetBody(S.name, sc.id, d.scores, d.fixes, d.note, v.weakest));
        // the kept sheet is added where the page holds the film, so the take that plays is not drawn again for it
        const all = p.score_sheets && typeof p.score_sheets === "object" ? p.score_sheets : (p.score_sheets = {});
        all[sc.id] = [...(Array.isArray(all[sc.id]) ? all[sc.id] : []), j.sheet];
        delete state.drafts[dk];
        toast(`Scene ${sc.id}: the score sheet is kept as a dated note. It changes nothing in the film.`);
        paint();
      } catch (e) { keep.disabled = false; toast(e.message, "bad"); }
    } });
    const past = (p.score_sheets && Array.isArray(p.score_sheets[sc.id]) ? p.score_sheets[sc.id] : []).filter((e) => e && e.scores).slice().reverse();
    return h("div", { cls: "sheetfold" }, head, h("div", { cls: "scoresheet", role: "group", "aria-label": `Score sheet for scene ${sc.id}` },
      h("p", { cls: "t-meta" }, `${sc.title ? `${sc.title}. ` : ""}${sheet.intro}`),
      rows,
      h("p", { cls: "t-body verdict" }, verdictWords(sheet, v)),
      h("p", { cls: "t-meta" }, sheet.pass.text),
      fixes,
      field("A note (optional)", note),
      h("div", {}, keep),
      h("p", { cls: "t-meta" }, ADVICE),
      past.length ? h("div", { cls: "past" }, h("p", { cls: "t-meta" }, `Kept for scene ${sc.id}`),
        h("ul", { cls: "ads-list" }, past.map((e) => h("li", {}, h("span", { cls: "t-meta" }, pastLine(sheet, e),
          e.title && e.title !== sc.title ? ` (the scene was called ${e.title})` : "",
          ...Object.entries(e.fixes || {}).map(([id, x]) => ` · fix for ${(sheet.lines.find((l) => l.id === id) || { area: id }).area}: ${x}`),
          e.note ? ` · ${e.note}` : ""))))) : null));
  };

  function paint() { box.replaceChildren(lookPart(), sheetPart()); }
  paint();
  return box;
}
