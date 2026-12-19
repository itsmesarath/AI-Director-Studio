// v7 phase 4: "Ask the director". A small panel: ask about the open shot or a scene, read the answer, and see every
// proposed change before it is kept (Show change). Nothing is saved, queued or generated from here; Keep is one Undo step.
import { iconEl } from "./icons.js";
import * as DL from "./director_logic.js";

const ST = { open: false, log: [], busy: false, useAI: false, draft: "" };

export const askIsOpen = () => ST.open;
export function toggleAsk(host, ctx) { ST.open = !ST.open; drawAsk(host, ctx); }

export function drawAsk(host, ctx) {
  host.querySelector(".csx-ask")?.remove();
  if (!ST.open || !ctx.S.p) return;
  const { h, S, vocab } = ctx;
  const redraw = () => drawAsk(host, ctx);
  const shotId = S.sel.drawer || S.sel.shot || null;
  const q = h("textarea", { rows: 2, "aria-label": "Your question for the director", placeholder: shotId ? `About ${shotId}: why this camera? make it tenser...` : "Name a shot (SH03) and ask: why this camera? make it tenser..." });
  q.value = ST.draft;
  q.addEventListener("input", () => { ST.draft = q.value; });
  const ai = h("input", { type: "checkbox", checked: ST.useAI, "aria-label": "Use the local AI", onchange: (e) => { ST.useAI = e.target.checked; } });
  const send = async () => {
    const text = q.value.trim();
    if (!text || ST.busy) return;
    ST.busy = true; ST.draft = "";
    const entry = { q: text, shot: shotId, state: "wait" };
    ST.log.push(entry); redraw();
    let j;
    try { j = await ctx.POST("/cs/api/director/ask", { name: S.name, project: S.p, message: text, shot: shotId, use_ai: ST.useAI }); } catch (e) { j = { ok: false, error: String(e) }; }
    ST.busy = false;
    Object.assign(entry, j.ok ? { ...j, state: (j.changes || []).length ? "new" : "done" } : { answer: j.error || "The director could not answer.", changes: [], state: "done", failed: true });
    drawAsk(host, ctx);
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
  const keep = (e) => {
    ctx.record && ctx.record();
    const recs = DL.applyChanges(S.p, e.changes);
    if (!recs.length) { e.state = "done"; redraw(); return; }
    e.state = "kept";
    ctx.record && ctx.record(`director: ${DL.shotsOf(e.changes).join(", ")}`);
    ctx.dirty(); ctx.render();
  };
  const item = (e) => h("div", { cls: "csx-ask-item" },
    h("div", { cls: "csx-ask-q" }, e.shot ? h("span", { cls: "csx-dim" }, e.shot + " · ") : null, e.q),
    e.state === "wait" ? h("div", { cls: "csx-dim", role: "status" }, ST.useAI ? "The director is thinking with the local AI..." : "The director is looking...") : h("div", { cls: e.failed ? "csx-warn" : "" }, e.answer),
    e.fallback ? h("div", { cls: "csx-dim" }, e.fallback) : null,
    (e.changes || []).length ? h("div", { cls: "csx-ask-changes" },
      h("b", {}, e.state === "kept" ? "Kept:" : e.state === "left" ? "Left out:" : "Show change:"),
      DL.visibleChanges(e.changes).map((c) => h("div", {}, DL.changeLine(c, vocab))),
      (e.fixed || []).length ? h("div", { cls: "csx-dfix" }, iconEl("check", 13), h("span", {}, h("b", {}, "Fixed by self-check: "), e.fixed.join("; "), ".")) : null,
      (e.warnings || []).map((w) => h("div", { cls: "csx-warn" }, w)),
      e.state === "new" ? h("div", { cls: "csx-row csx-dbtns" },
        h("button", { cls: "csx-dbtn csx-primary", onclick: () => keep(e) }, iconEl("check", 14), "Keep"),
        h("button", { cls: "csx-dbtn", onclick: () => { e.state = "left"; redraw(); } }, "Leave out")) : null) : null);
  const list = h("div", { cls: "csx-ask-log", "aria-live": "polite" }, ST.log.length ? ST.log.slice(-8).map(item)
    : h("div", { cls: "csx-dim" }, "Ask why a shot is framed the way it is, or ask for a change. You see every change before it is kept, and Undo takes it back."));
  const panel = h("aside", { cls: "csx-ask", "aria-label": "Ask the director" },
    h("div", { cls: "csx-row" }, iconEl("wand", 15), h("b", {}, "Ask the director"), h("span", { cls: "csx-spacer" }),
      ST.log.length ? h("button", { cls: "csx-ghost", onclick: () => { ST.log = []; redraw(); } }, "Clear") : null,
      h("button", { cls: "csx-ghost csx-icon-btn", "aria-label": "Close", title: "Close", onclick: () => { ST.open = false; ctx.render(); } }, iconEl("x"))),
    list, q,
    h("div", { cls: "csx-row" }, h("button", { cls: "csx-primary", disabled: ST.busy, onclick: send }, iconEl("arrow-right", 14), "Ask"),
      h("label", { cls: "csx-row csx-dim", title: "Off: quick answers from the director's rules. On: the local AI (free, on this computer; Ollama must be open)." }, ai, "local AI"),
      h("span", { cls: "csx-spacer" }), h("span", { cls: "csx-dim" }, "Never saves or generates.")));
  host.append(panel);
  list.scrollTop = list.scrollHeight;
}
