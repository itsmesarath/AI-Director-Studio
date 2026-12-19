import { h, btn } from "./ui.js";
import { minutesWord } from "./budget_logic.js";

// The unstarted list belongs to this tab. The running list belongs to the server.
const staged = new Map();
const keyFor = p => JSON.stringify([p.name, p.created]);
const qualityName = q => q === "pih3_1080" ? "pi-H3 · 1080p" : q;
const meta = t => h("p", { cls: "t-meta" }, t);
const row = (...kids) => h("div", { cls: "dir-row" }, kids);

export function stageClip(ctx, sh, card, request, text, rev) {
  const { S } = ctx, p = S.data.project, key = keyFor(p);
  if (rev !== p.rev) return ctx.toast("This run card has changed. Open it again.", "bad");
  const list = staged.get(key) || [];
  const item = { id: sh.id, rev, request, text, minutes: card.minutes, engine: card.engine };
  const i = list.findIndex(c => c.id === sh.id);
  if (i < 0) list.push(item); else list[i] = item;
  staged.set(key, list);
  ctx.S.root.querySelectorAll(".ads-toast[data-stage]").forEach(t => t.remove());
  const note = ctx.toast(sh.id + (i < 0 ? " added" : " updated") + " · " + list.length + " staged. Nothing started.", "info", ["View queue", () => {
    if (S.data?.project && keyFor(S.data.project) === key) ctx.openQueue();
  }]);
  note.dataset.stage = "1";
}

export function clipQueue(ctx) {
  const { S } = ctx, p = S.data.project, name = S.name, key = keyFor(p);
  const area = h("section", { cls: "dir-stack dir-check" });
  let queue, error = "", sending = false, loading = true;
  const list = staged.get(key) || [];
  const current = () => area.isConnected && S.name === name;
  function paint() {
    const active = queue?.status === "running", stale = list.some(c => c.rev !== p.rev);
    const total = list.every(c => Number.isFinite(c.minutes)) ? minutesWord(list.reduce((n,c) => n+c.minutes,0)) : "";
    const action = (label, fn, disabled, main = false) => btn(label, { onclick: fn, disabled: sending || disabled, main });
    const children = [
      row(h("h2", { cls: "t-section" }, "Clip queue"), meta(active ? "Running on the server" : list.length + " staged" + (total && list.length ? " · " + total : "")),
        active ? action(queue.stopping ? "Stopping…" : "Stop after current clip", () => send("stop"), queue.stopping) : null),
      meta("On the Board, open Make the clip and choose Add to queue for each independent pi-H3 1080p, Preview or Final shot. Start here after reviewing the list. Staged choices last until reload."),
      meta("Once started, you can close the browser. Keep ComfyUI running and the computer awake. A failure stops the queue. No retries or automatic approvals.")
    ];
    if (error) children.push(row(h("p", { cls: "dir-warn" }, error), action("Read status", poll)));
    if (queue) {
      children.push(h("strong", {}, active ? "Current run" : "Last run · " + queue.status));
      for (const it of queue.items) children.push(row(
        h("strong", {}, it.id), meta(qualityName(it.quality) + " · seed " + it.seed + " · " + it.state + (it.take ? " · take " + it.take : "")),
        it.take ? btn("Open shot", { quiet: true, onclick: () => ctx.goTo({ kind: "clip", id: it.id }) }) : null));
      if (queue.error) children.push(h("p", { cls: "dir-warn" }, queue.error));
    }
    if (list.length) {
      if (stale) children.push(h("p", { cls: "dir-warn" }, "The project changed. Remove or replace outdated run cards before starting."));
      list.forEach((c,i) => children.push(h("details", {},
        h("summary", {}, (i+1) + ". " + c.id + " · " + qualityName(c.request.quality) + " · " + c.engine + " · " +
          (c.request.seed == null || c.request.seed === "" ? "new seed" : "seed " + c.request.seed) +
          (c.rev !== p.rev ? " · outdated" : "") + " · " + (minutesWord(c.minutes) || "time unknown")),
        h("p", { cls: "dir-words" }, c.text),
        row(action("Earlier", () => { list.splice(i-1,0,...list.splice(i,1)); paint(); }, !i),
          action("Remove", () => { list.splice(i,1); paint(); })))));
      children.push(row(action("Start " + list.length + (list.length === 1 ? " clip" : " clips"), () => send("start"),
          active || loading || stale || !!error, true), action("Clear staged", () => { list.length = 0; paint(); })));
    }
    area.replaceChildren(...children);
  }
  async function send(action) {
    if (sending) return;
    sending = true; paint();
    try {
      const body = action === "start" ? { name, created: p.created, rev: p.rev, confirm: "START_CLIP_QUEUE", cards: list.map(c => c.request) } : { name };
      const r = await ctx.post("/ads/api/clips/" + action, body);
      if (action === "start") list.length = 0;
      queue = r.queue; error = "";
      if (S.name === name && S.data && action === "start") {
        S.data.clip_queue = queue;
        ctx.watchRuns();
        if (current()) setTimeout(poll, 1200);
      }
    } catch (e) { error = e.message; }
    finally { sending = false; if (current()) paint(); }
  }
  async function poll() {
    if (!current()) return;
    if (sending) { setTimeout(poll, 1200); return; }

    try {
      const r = await ctx.get("/ads/api/clips/status?name=" + encodeURIComponent(name));
      if (!current() || sending) return;
      queue = r.queue; error = "";
      if (queue?.status === "running" && S.data.clip_queue?.status !== "running") {
        S.data.clip_queue = queue; ctx.watchRuns();
      }
    } catch (e) { error = e.message; }
    loading = false;
    if (!current()) return;
    paint();
    if (!error && queue?.status === "running") setTimeout(poll, 1800);
  }
  paint(); setTimeout(poll, 0);
  return area;
}
