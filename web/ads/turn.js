// AI Director Studio: turn the camera. A place has one picture, so a new angle of it used to be invented. Here the
// place's picture is a set: the camera stays where it stood and turns, what it has already seen is kept exactly, and
// only the rest is drawn new. Each approved angle joins the set, so the next turn starts from it. One press makes one
// picture, a draft in the place's folder. The page only asks and starts; the rules are in ads/placeset.py.
import { h, btn, field } from "./ui.js";
import { select } from "./library.js";

export function openTurn(ctx, it) {
  const { S, get, post, reload, dialog, toast, watchRuns } = ctx;
  const base = it.base || it.id;
  const body = h("div", { cls: "ads-sizes" });
  const why = h("span", { cls: "ads-why grow" });
  const go = btn("Make this angle", { main: true, disabled: true, onclick: () => make() });
  const d = dialog(`Turn the camera: ${S.data.names[base] || base}`, body, [why, btn("Close", { quiet: true, onclick: () => d.remove() }), go]);
  d.querySelector(".ads-dialog").classList.add("is-wide");
  d.setAttribute("data-keep", "");
  const m = { side: 1, deg: null, words: null, card: null, busy: false };
  const there = h("textarea", { rows: 3, maxlength: 600, "aria-label": "What is there, that way", oninput: () => { m.words = there.value; } });
  const fail = (e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };

  async function load() {
    const yaw = m.side * (m.deg || 30);
    const q = new URLSearchParams({ name: S.name, id: base, yaw: String(yaw) });
    if (m.words != null) q.set("differs", m.words);
    try {
      m.card = await get("/ads/api/library/turn_plan?" + q);
      if (m.deg == null) {  // open on the next step past what the set has, to the right
        const far = Math.max(0, ...m.card.views.map((v) => v.yaw));
        m.deg = Math.min(180, far + m.card.step);
        if (m.deg !== 30) return load();
      }
      if (m.words == null) there.value = m.card.differs || "";
      why.style.color = "";
      why.textContent = "";
    } catch (e) { m.card = null; fail(e); }
    draw();
  }

  async function make() {
    if (m.busy || !m.card || m.card.blocked) return;
    m.busy = true;
    go.disabled = true;
    try {
      const r = await post("/ads/api/library/turn", { name: S.name, id: base, yaw: m.side * m.deg, differs: there.value, confirm: m.card.confirm });
      toast(`Started: ${S.data.names[base] || base}, ${m.card.label}`);
      d.remove();
      await reload();
      if (watchRuns) watchRuns();
      if (ctx.select && r.run && r.run.item) ctx.select("item", r.run.item);
    } catch (e) { m.busy = false; fail(e); draw(); }
  }

  function draw() {
    const c = m.card;
    // the usual steps, and the next step past what the set has when that is not one of them (the wide view's side views sit at 58)
    const steps = [...new Set([30, 60, 90, 120, 150, 180, m.deg])].sort((a, b) => a - b);
    const kids = [h("p", { cls: "t-body dim" }, "The camera stays where it stood for this place's picture and turns. What it has already seen is kept exactly as it is; the rest is drawn new, to match. Each angle you approve joins the set, so the next turn starts from it.")];
    if (c) {
      kids.push(h("p", { cls: "t-meta" }, "The set so far: " + c.views.map((v) => v.label).join(", ") + "."));
      kids.push(h("div", { cls: "ads-blockrow" },
        field("Which way", select(null, [["1", "To the right"], ["-1", "To the left"]], String(m.side), (v) => { m.side = Number(v); m.words = null; load(); }, "Which way the camera turns")),
        field("How far", select(null, steps.map((s) => [String(s), s === 180 ? "Right round (the reverse)" : `${s} degrees`]), String(m.deg), (v) => { m.deg = Number(v); m.words = null; load(); }, "How far the camera turns"))));
      kids.push(field("What is there, that way", there, "Say what stands on that side, in a few words. Without it the engine tends to repeat what the place's own picture shows."));
      if (c.blocked) kids.push(h("p", { cls: "t-body", style: { color: "var(--warn)" } }, c.blocked));
      else if (c.plan) {
        const known = Math.round((c.plan.set.known || 0) * 100);
        kids.push(h("p", { cls: "t-body" }, `${c.exists ? "This angle exists: a new draft of it will be made. " : ""}About ${known} per cent of the frame is already known from the set. Made at ${c.plan.width} x ${c.plan.height}` +
          (c.engine ? ` with ${c.engine.label}` : "") + (c.minutes ? `, about ${c.minutes} min` : "") + "."));
        (c.plan.warnings || []).forEach((w) => kids.push(h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, w)));
      }
    }
    body.replaceChildren(...kids);
    go.disabled = m.busy || !c || !!c.blocked || !c.plan;
  }
  load();
}

// The wide view: the place's side views made WITH the place. One picture three frames wide, the place's own picture in
// the middle and kept exactly, what lies to its left and right drawn in the same run. Cut in three, the views cannot
// disagree: the left and right ones arrive as drafts in the place's folder.
export function openWide(ctx, it) {
  const { S, get, post, reload, dialog, toast, watchRuns } = ctx;
  const base = it.base || it.id;
  const body = h("div", { cls: "ads-sizes" });
  const why = h("span", { cls: "ads-why grow" });
  const go = btn("Make the wide view", { main: true, disabled: true, onclick: () => make() });
  const d = dialog(`The wide view: ${S.data.names[base] || base}`, body, [why, btn("Close", { quiet: true, onclick: () => d.remove() }), go]);
  d.querySelector(".ads-dialog").classList.add("is-wide");
  d.setAttribute("data-keep", "");
  const m = { words: null, card: null, busy: false };
  const there = h("textarea", { rows: 3, maxlength: 600, "aria-label": "What lies to the left and right", oninput: () => { m.words = there.value; } });
  const fail = (e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };

  async function load() {
    const q = new URLSearchParams({ name: S.name, id: base });
    try {
      m.card = await get("/ads/api/library/wide_plan?" + q);
      there.value = m.card.differs || "";
    } catch (e) { m.card = null; fail(e); }
    draw();
  }

  async function make() {
    if (m.busy || !m.card || m.card.blocked) return;
    m.busy = true;
    go.disabled = true;
    try {
      const r = await post("/ads/api/library/wide", { name: S.name, id: base, differs: there.value, confirm: m.card.confirm });
      toast(`Started: the wide view of ${S.data.names[base] || base}`);
      d.remove();
      await reload();
      if (watchRuns) watchRuns();
      if (ctx.select && r.run && r.run.item) ctx.select("item", r.run.item);
    } catch (e) { m.busy = false; fail(e); draw(); }
  }

  function draw() {
    const c = m.card;
    const kids = [h("p", { cls: "t-body dim" }, "One picture three frames wide: this place's own picture in the middle, kept exactly as it is, and what lies to its left and right drawn in the same run. The left and right frames are then added to this folder as views of the place. They are cut from one picture, so they cannot disagree with the front or with each other.")];
    if (c) {
      kids.push(field("What lies to the left and right", there, "A few words on what stands either side of the place's own view. Without them the engine carries on with more of what the place's picture shows."));
      if (c.blocked) kids.push(h("p", { cls: "t-body", style: { color: "var(--warn)" } }, c.blocked));
      else if (c.plan) {
        const fw = Math.round(c.plan.width / c.frames);
        kids.push(h("p", { cls: "t-body" }, `${c.exists ? "This place has a wide view: a new draft of it, and of the two side views, will be made. " : ""}Made at ${c.plan.width} x ${c.plan.height}` +
          (c.engine ? ` with ${c.engine.label}` : "") + `, each view ${fw} x ${c.plan.height}. It takes two to three minutes.`));
        kids.push(h("p", { cls: "t-meta" }, "A frame slid across the wide view is a pan, exact and instant: give a shot the wide view as its place (Which version) and set its Blocking."));
      }
    }
    body.replaceChildren(...kids);
    go.disabled = m.busy || !c || !!c.blocked || !c.plan;
  }
  load();
}

// A three-view sheet: a person seen close, from the front and from behind on one sheet (a thing in three-quarter view,
// from the front and from behind), made from its own approved picture. One press makes one picture, a draft in the
// folder; once approved, a shot's reference clip uses it unless the shot chooses another version. Rules: ads/recipes.py.
const SHEET_LEFT = "The sheet is added to the folder when you press, and stays there if the run cannot start.";

export function openSheet(ctx, it) {
  const { S, get, post, reload, dialog, toast, watchRuns } = ctx;
  const base = it.base || it.id;
  const body = h("div", { cls: "ads-sizes" });
  const why = h("span", { cls: "ads-why grow" });
  const go = btn("Make the sheet", { main: true, disabled: true, onclick: () => make() });
  const d = dialog(`Three-view sheet: ${S.data.names[base] || base}`, body, [why, btn("Close", { quiet: true, onclick: () => d.remove() }), go]);
  d.setAttribute("data-keep", "");
  const m = { card: null, busy: false };
  const fail = (e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };

  async function load() {
    try { m.card = await get("/ads/api/library/sheet_plan?" + new URLSearchParams({ name: S.name, id: base })); } catch (e) { m.card = null; fail(e); }
    draw();
  }

  async function make() {
    if (m.busy || !m.card || m.card.blocked) return;
    m.busy = true;
    go.disabled = true;
    try {
      const r = await post("/ads/api/library/sheet", { name: S.name, id: base, confirm: m.card.confirm });
      toast(`Started: the three-view sheet of ${S.data.names[base] || base}`);
      d.remove();
      await reload();
      if (watchRuns) watchRuns();
      if (ctx.select && r.run && r.run.item) ctx.select("item", r.run.item);
    } catch (e) { m.busy = false; fail(e); draw(); }
  }

  function draw() {
    const c = m.card;
    const kids = [h("p", { cls: "t-body dim" }, it.kind === "person"
      ? "One sheet with three views of the same person, made from the approved picture: a large head-and-shoulders close-up, the whole figure from the front and from behind, on plain warm off-white."
      : "One sheet with three views of the same thing, made from the approved picture: a large three-quarter view, then straight from the front and from behind, on a plain light background.")];
    if (c) {
      if (c.blocked) kids.push(h("p", { cls: "t-body", style: { color: "var(--warn)" } }, c.blocked));
      else if (c.plan) {
        kids.push(h("p", { cls: "t-body" }, `${c.exists ? "This folder has a sheet: a new draft of it will be made. " : ""}Made at ${c.plan.width} x ${c.plan.height}` + (c.engine ? ` with ${c.engine.label}` : "") + "."));
        kids.push(h("p", { cls: "t-meta" }, "It arrives as a draft. Once it is approved, clips made from reference pictures use it unless the shot chooses another version (Which version). Stills keep the single picture."));
        kids.push(h("p", { cls: "t-meta" }, c.note || SHEET_LEFT));
        (c.plan.warnings || []).forEach((w) => kids.push(h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, w)));  // what to look at in the words
        kids.push(h("p", { cls: "t-meta t-mono", style: { marginTop: "8px" } }, c.plan.prompt));
      }
    }
    body.replaceChildren(...kids);
    go.disabled = m.busy || !c || !!c.blocked || !c.plan;
  }
  load();
}
