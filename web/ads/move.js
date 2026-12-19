// AI Director Studio: move the camera. Beside Turn the camera, not in its place: Turn keeps the camera where it stood
// and keeps what it saw pixel for pixel; Move takes the camera to another spot round the place (low, high, closer) and
// the whole picture is drawn again (Qwen-Image-Edit 2511 with the multiple-angles LoRA). The line the model is given is
// the app's own and is shown as it is. One press makes one picture, a draft view in the place's folder.
// The page only asks and starts; the rules are in ads/placeset.py, ads/recipes.py and ads/runs.py (move_card, move).
import { h, btn, field } from "./ui.js";
import { select } from "./library.js";
import { pickDefault, moveQuery, sizeText, minutesText } from "./move_logic.js";

// `from`: the three words to open on (a moved view asks for a new draft of itself); else the first the card offers.
export function openMove(ctx, it, from) {
  const { S, get, post, reload, dialog, toast, watchRuns } = ctx;
  const base = it.base || it.id;
  const body = h("div", { cls: "ads-sizes" });
  const why = h("span", { cls: "ads-why grow" });
  const go = btn("Make this view", { main: true, disabled: true, onclick: () => make() });
  const d = dialog(`Move the camera: ${S.data.names[base] || base}`, body, [why, btn("Close", { quiet: true, onclick: () => d.remove() }), go]);
  d.querySelector(".ads-dialog").classList.add("is-wide");
  d.setAttribute("data-keep", "");
  const m = { move: from && from.direction ? { direction: from.direction, height: from.height, distance: from.distance } : null, card: null, busy: false, asked: 0 };
  const fail = (e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };

  async function load() {
    const k = ++m.asked;  // the newest question wins: an older answer that comes late is dropped
    try {
      const c = await get("/ads/api/library/move_plan?" + moveQuery(S.name, base, m.move || {}));
      if (k !== m.asked) return;
      m.card = c;
      m.asking = false;
      if (!m.move) { m.move = pickDefault(c.choices); return load(); }  // the first read tells the page the words; the second is the card for them
      why.style.color = "";
      why.textContent = "";
    } catch (e) { if (k !== m.asked) return; m.card = null; m.asking = false; fail(e); }
    draw();
  }

  // the card on screen is the one for the words chosen: a word changed and its card not back yet starts nothing
  const current = () => { const c = m.card; return !!(c && m.move && !m.asking && (!c.move || ["direction", "height", "distance"].every((k) => c.move[k] === m.move[k]))); };

  async function make() {
    const c = m.card;
    if (m.busy || !c || c.blocked || !c.plan || !current()) return;
    m.busy = true;  // a second click while the first is on its way sends nothing
    go.disabled = true;
    try {
      const r = await post("/ads/api/library/move", { name: S.name, id: base, ...m.move, confirm: c.confirm });
      toast(`Started: ${S.data.names[base] || base}, ${c.label}`);
      d.remove();
      await reload();
      if (watchRuns) watchRuns();
      if (ctx.select && r.run && r.run.item) ctx.select("item", r.run.item);
    } catch (e) { m.busy = false; fail(e); draw(); }
  }

  const pick = (k) => (v) => { m.move = { ...m.move, [k]: v }; m.asking = true; go.disabled = true; load(); };
  const row = (a, b) => [h("span", { cls: "t-meta" }, a), h("span", { cls: "t-body" }, b)];

  function draw() {
    const c = m.card;
    const kids = [h("p", { cls: "t-body dim" }, "The camera goes to another spot round this place, and can go low, high or closer. The whole picture is drawn again, so small details will differ from the place's own picture. Use Turn the camera when the details must match exactly.")];
    if (c && m.move) {
      const ch = c.choices || {};
      kids.push(field("Where the camera goes", select(null, ch.directions || [], m.move.direction, pick("direction"), "Where the camera goes"),
        "Straight in front is not offered: that is where the place's own picture was taken, and the model gives the same picture back."));
      // one field a row, as the direction: side by side the boxes were cut to "Eye l..." and "Med..." (dev server, 2026-11-19)
      kids.push(field("Height", select(null, ch.heights || [], m.move.height, pick("height"), "Height")));
      kids.push(field("Distance", select(null, ch.distances || [], m.move.distance, pick("distance"), "Distance")));
      if (c.line) kids.push(field("The line the model is given", h("p", { cls: "t-body t-mono", "data-part": "line" }, c.line), "The Studio writes this line; it is not edited here."));
      if (c.plan) {
        const mem = c.memory && c.memory.free ? ` Free now: ${c.memory.free}.` : "";
        kids.push(h("div", { cls: "ads-kv" },
          row("Size", sizeText(c)),
          row("Time", minutesText(c.minutes)),
          row("GPU", (c.gpu_note || "") + mem),
          row("Licence", c.licence || "not stated")));
        if (c.memory && c.memory.warn) kids.push(h("p", { cls: "t-meta", "data-memory": "low", style: { color: "var(--warn)" } }, c.memory.warn));
        (c.plan.warnings || []).forEach((w) => kids.push(h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, w)));
      }
      if (c.exists) kids.push(h("p", { cls: "t-body" }, "This view exists: a new draft of it will be made."));
      kids.push(h("p", { cls: "t-meta" }, c.note || "The view is added to the place's folder when you press, and stays there if the run cannot start."));
      if (c.blocked) kids.push(h("p", { cls: "t-body", "data-part": "blocked", style: { color: "var(--warn)" } }, c.blocked));
    }
    body.replaceChildren(...kids);
    go.disabled = m.busy || !c || !!c.blocked || !c.plan || !current();
  }
  load();
}
