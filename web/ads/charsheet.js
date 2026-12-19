// AI Director Studio: Character sheet, six panels (H3 reference). One still picture of a person or a thing from MiniMax
// H3's reference model, made from its approved picture: the whole figure from the front, in profile and from behind on
// top, three heads below (a thing: three views and three close-ups of its details). It arrives as a draft version of the
// same sheet as the three-view sheet. One press sends the card's confirm word and starts one run. The settings are
// learned from Mickmumpitz's public H3 workflow pack; the wording is the Studio's own. Rules: ads/refsheet.py.
import { h, btn, field } from "./ui.js";
import { select } from "./library.js";
import { minutesText } from "./move_logic.js";
import { charsheetQuery, qualityChoices, offeredQuality, sizeText, panelsText, existsText } from "./charsheet_logic.js";

export function openCharsheet(ctx, it) {
  const { S, get, post, reload, dialog, toast, watchRuns } = ctx;
  const base = it.base || it.id;
  const name = S.data.names[base] || base;
  const body = h("div", { cls: "ads-sizes" });
  const why = h("span", { cls: "ads-why grow" });
  const go = btn("Make the sheet", { main: true, disabled: true, onclick: () => make() });
  const d = dialog(`Character sheet, six panels: ${name}`, body, [why, btn("Close", { quiet: true, onclick: () => d.remove() }), go]);
  d.querySelector(".ads-dialog").classList.add("is-wide");
  d.setAttribute("data-keep", "");
  const m = { quality: "fast", card: null, busy: false, asked: 0, asking: true };
  const fail = (e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };

  async function load() {
    const k = ++m.asked;  // the newest question wins: an older answer that comes late is dropped
    m.asking = true;
    try {
      const c = await get("/ads/api/library/charsheet_plan?" + charsheetQuery(S.name, base, m.quality));
      if (k !== m.asked) return;
      const q = offeredQuality(c, m.quality);
      if (q !== m.quality) { m.quality = q; return load(); }
      m.card = c;
      m.asking = false;
      why.style.color = "";
      why.textContent = "";
    } catch (e) { if (k !== m.asked) return; m.card = null; m.asking = false; fail(e); }
    draw();
  }

  // the card on screen is the one for the quality chosen: a changed quality whose card is not back yet starts nothing
  const current = () => { const c = m.card; return !!(c && !m.asking && c.quality === m.quality); };

  async function make() {
    const c = m.card;
    if (m.busy || !c || c.blocked || !c.plan || !current()) return;
    m.busy = true;  // a second click while the first is on its way sends nothing
    go.disabled = true;
    try {
      const r = await post("/ads/api/library/charsheet", { name: S.name, id: base, quality: m.quality, confirm: c.confirm });
      toast(`Started: the six-panel character sheet of ${name}`);
      d.remove();
      await reload();
      if (watchRuns) watchRuns();
      if (ctx.select && r.run && r.run.item) ctx.select("item", r.run.item);
    } catch (e) { m.busy = false; fail(e); draw(); }
  }

  const row = (a, b) => [h("span", { cls: "t-meta" }, a), h("span", { cls: "t-body" }, b)];

  function draw() {
    const c = m.card;
    const kids = [h("p", { cls: "t-body dim" }, it.kind === "person"
      ? "One still picture in two rows of three panels, made by MiniMax H3's reference model from the approved picture: the whole figure from the front, in profile and from behind, and three close-ups of the head, each with another expression."
      : "One still picture in two rows of three panels, made by MiniMax H3's reference model from the approved picture: the whole thing in three-quarter view, from the front and from behind, and three close-ups of its details.")];
    const qs = qualityChoices(c);
    if (qs.length) kids.push(field("Quality", select(null, qs, m.quality, (v) => { m.quality = v; go.disabled = true; load(); }, "Quality"), "Full holds the picture better and takes much longer."));
    if (c) {
      const mem = c.memory && c.memory.free ? `Free now: ${c.memory.free}.` : "Not known";
      if (c.width) kids.push(h("div", { cls: "ads-kv" },
        row("Size", sizeText(c)),
        row("Panels", panelsText(c)),
        row("Time", minutesText(c.minutes)),
        row("GPU", mem)));
      if (c.memory && c.memory.warn) kids.push(h("p", { cls: "t-meta", "data-memory": "low", style: { color: "var(--warn)" } }, c.memory.warn));
      (c.warnings || []).forEach((w) => kids.push(h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, w)));
      (c.notes || []).forEach((n) => kids.push(h("p", { cls: "t-meta" }, n)));
      kids.push(h("p", { cls: "t-meta", "data-part": "train" }, c.train));
      const ex = existsText(c);
      if (ex) kids.push(h("p", { cls: "t-body" }, ex));
      if (c.plan) {
        kids.push(h("p", { cls: "t-meta" }, "It arrives as a draft. Once it is approved, clips made from reference pictures use it unless the shot chooses another version (Which version). Stills keep the single picture."));
        kids.push(h("p", { cls: "t-meta" }, c.note));
        kids.push(h("p", { cls: "t-meta t-mono", style: { marginTop: "8px" } }, c.prompt));
      }
      if (c.blocked) kids.push(h("p", { cls: "t-body", "data-part": "blocked", style: { color: "var(--warn)" } }, c.blocked));
    }
    body.replaceChildren(...kids);
    go.disabled = m.busy || !c || !!c.blocked || !c.plan || !current();
  }
  draw();
  load();
}
