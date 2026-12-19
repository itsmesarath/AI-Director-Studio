// AI Director Studio: Views of this place. One MiniMax H3 reference clip walks the camera half way round the place, with
// where the camera is said at about every second (the view test of 2026-11-24, takes 7 and 8), and four views are cut
// out of it, at about 45, 90, 135 and 180 degrees. Each arrives as a draft view in the place's folder. It is a clip: one
// press sends the clip's confirm word, taken from the card, and starts one clip. The page only asks and starts; the
// rules are in ads/placeviews.py.
import { h, btn, field } from "./ui.js";
import { select } from "./library.js";
import { minutesText } from "./move_logic.js";
import { SIDES, viewsQuery, qualityChoices, offeredQuality, lengthText, anglesText, existsText } from "./views_logic.js";

export function openViews(ctx, it) {
  const { S, get, post, reload, dialog, toast, watchRuns } = ctx;
  const base = it.base || it.id;
  const name = S.data.names[base] || base;
  const body = h("div", { cls: "ads-sizes" });
  const why = h("span", { cls: "ads-why grow" });
  const go = btn("Make the views", { main: true, disabled: true, onclick: () => make() });
  const d = dialog(`Views of this place: ${name}`, body, [why, btn("Close", { quiet: true, onclick: () => d.remove() }), go]);
  d.querySelector(".ads-dialog").classList.add("is-wide");
  d.setAttribute("data-keep", "");
  const m = { side: "right", quality: "preview", card: null, busy: false, asked: 0, asking: true };
  const fail = (e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };

  async function load() {
    const k = ++m.asked;  // the newest question wins: an older answer that comes late is dropped
    m.asking = true;
    try {
      const c = await get("/ads/api/library/views_plan?" + viewsQuery(S.name, base, m.side, m.quality));
      if (k !== m.asked) return;
      // the quality asked for is not offered on this computer (Preview without the turbo LoRA): ask again at the first
      // one it offers, so the box and the card say the same and the button can come on
      const q = offeredQuality(c, m.quality);
      if (q !== m.quality) { m.quality = q; return load(); }
      m.card = c;
      m.asking = false;
      why.style.color = "";
      why.textContent = "";
    } catch (e) { if (k !== m.asked) return; m.card = null; m.asking = false; fail(e); }
    draw();
  }

  // the card on screen is the one for the side and quality chosen: one changed and its card not back yet starts nothing
  const current = () => { const c = m.card; return !!(c && !m.asking && c.side === m.side && c.quality === m.quality); };

  async function make() {
    const c = m.card;
    if (m.busy || !c || c.blocked || !c.plan || !current()) return;
    m.busy = true;  // a second click while the first is on its way sends nothing
    go.disabled = true;
    try {
      const r = await post("/ads/api/library/views", { name: S.name, id: base, side: m.side, quality: m.quality, confirm: c.confirm });
      toast(`Started: views of ${name}, to the ${m.side}`);
      d.remove();
      await reload();
      if (watchRuns) watchRuns();
      if (ctx.select && r.run && r.run.item) ctx.select("item", r.run.item);
    } catch (e) { m.busy = false; fail(e); draw(); }
  }

  const pick = (k) => (v) => { m[k] = v; go.disabled = true; load(); };
  const row = (a, b) => [h("span", { cls: "t-meta" }, a), h("span", { cls: "t-body" }, b)];

  function draw() {
    const c = m.card;
    const kids = [h("p", { cls: "t-body dim" }, "One clip goes half way round this place, starting from its approved picture, and four views are cut out of it. Each is a frame of the same shot, so the place stays the same in all of them. They arrive as drafts in the place's folder.")];
    kids.push(field("Which way", select(null, SIDES, m.side, pick("side"), "Which way the camera goes round")));
    const qs = qualityChoices(c);
    if (qs.length) kids.push(field("Quality", select(null, qs, m.quality, pick("quality"), "Quality"), "Final holds the detail better and takes much longer."));
    if (c) {
      const mem = c.memory && c.memory.free ? `Free now: ${c.memory.free}.` : "Not known";
      if (c.frames) kids.push(h("div", { cls: "ads-kv" },
        row("Length", lengthText(c)),
        row("Views", anglesText(c)),
        row("Time", minutesText(c.minutes)),
        row("GPU", mem)));
      if (c.memory && c.memory.warn) kids.push(h("p", { cls: "t-meta", "data-memory": "low", style: { color: "var(--warn)" } }, c.memory.warn));
      (c.warnings || []).forEach((w) => kids.push(h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, w)));
      (c.notes || []).forEach((n) => kids.push(h("p", { cls: "t-meta" }, n)));
      const ex = existsText(c);
      if (ex) kids.push(h("p", { cls: "t-body" }, ex));
      if (c.blocked) kids.push(h("p", { cls: "t-body", "data-part": "blocked", style: { color: "var(--warn)" } }, c.blocked));
    }
    body.replaceChildren(...kids);
    go.disabled = m.busy || !c || !!c.blocked || !c.plan || !current();
  }
  draw();
  load();
}
