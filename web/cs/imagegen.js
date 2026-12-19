// v5 panels: Reference Image Analysis (World), Generate (Cast / World / Frames), fix tools, Check rows.
import * as L from "./imagegen_logic.js";

let ENG = null;
async function engines(ctx) { if (!ENG) { const j = await ctx.GET("/cs/api/image/engines?name=" + encodeURIComponent(ctx.S.name || "")); ENG = j.ok ? j.engines : []; } return ENG; }
const typed = async (ctx, title, text) => L.typedOk(await ctx.promptBox(title, text + `\n\nType ${L.CONFIRM} to go ahead:`));

function badge(h, e) { return h("span", { cls: "csx-pill " + L.badgeClass(e.badge), title: L.licenceLine(e) }, L.BADGE_LABEL[e.badge] || e.badge); }

export function generatePanel(ctx, step, ids, opts = {}) {
  const { h } = ctx;
  const target = L.targetFor(step, ids);
  const box = h("div", { cls: "csx-panel csx-imagegen" }, h("h4", {}, opts.title || "Generate (local)"), h("div", { cls: "csx-dim" }, "loading engines…"));
  engines(ctx).then((list) => {
    const es = L.enginesFor(list, step);
    const st = { engine: (es.find((e) => e.usable) || es[0] || {}).id, seed: 1, extra: "" };
    const sel = h("select", { onchange: () => { st.engine = sel.value; draw(); } }, es.map((e) => h("option", { value: e.id, selected: e.id === st.engine, disabled: e.badge === "red" && !e.usable }, `${e.label}${e.usable ? "" : " (not ready)"}`)));
    const seed = h("input", { type: "number", value: 1, step: 1, style: { width: "5em" }, onchange: () => { st.seed = +seed.value || 1; } });
    const extra = h("input", { placeholder: "optional note (kept short; locked text is used as is)", style: { flex: 1 }, onchange: () => { st.extra = extra.value; } });
    const info = h("div", { cls: "csx-dim" });
    const asset = L.assetOf(ctx.S.p, target);
    const versions = h("div", { cls: "csx-row csx-slots" }, ((asset && asset.versions) || []).slice(-4).map((v) => h("div", { cls: "csx-slot" },
      h("div", { cls: "csx-slot-label" }, `v${v.version} · ${v.engine} · seed ${v.seed ?? "-"}${v.locked ? " · 🔒" : ""}`),
      h("img", { src: ctx.fileSrc(v.path, 240) }),
      v.locked ? null : h("button", { onclick: async () => { if (!(await ctx.confirmBox("Promote to locked", `Lock v${v.version} of ${target}? The previous locked version is archived, never deleted.`, "Lock"))) return; await ctx.serverAction("/cs/api/image/promote", { target, path: v.path, confirm: "LOCK" }); } }, "Lock this"))));
    const draw = () => { const e = es.find((x) => x.id === st.engine); const [ok, why] = L.canGenerate(e); info.replaceChildren(e ? badge(h, e) : "", " ", e ? L.licenceLine(e) : "", e ? ` · ~${e.est_s ?? "?"} s · ${e.vram_gb ?? "?"} GB VRAM` : "", ok ? "" : " · " + why); go.disabled = !ok; };
    const run = async (op) => {
      const e = es.find((x) => x.id === st.engine);
      const left = L.rerollsLeft(ctx.S.p.image_jobs, target);
      if (op === "reroll" && left <= 0) return ctx.toast("Re-roll cap reached (2). Use a fix tool or lock what you have.", "warn", 7000);
      const pv = await ctx.POST("/cs/api/image/graph", { name: ctx.S.name, step, engine: st.engine, seed: st.seed, extra: st.extra, ...ids });
      if (!pv.ok) return ctx.toast(pv.error, "fail", 9000);
      if (!(await typed(ctx, "Generate image", `${e.label} · ${L.licenceLine(e)}\nTarget ${target} (saved as a new version; locked files are never overwritten)\nLoads: ${pv.models.join(", ")}\nPrompt:\n${pv.prompt.slice(0, 900)}`))) return ctx.toast("not generated");
      const j = await ctx.serverAction("/cs/api/image/generate", { step, engine: st.engine, seed: st.seed, extra: st.extra, op, confirm: L.CONFIRM, client_id: ctx.clientId, ...ids });
      if (j.ok) ctx.toast("Queued. Click Refresh when it has finished.", "pass");
    };
    const go = h("button", { cls: "csx-primary", onclick: () => run("generate") }, "Generate…");
    const rr = h("button", { onclick: () => { st.seed += 1; seed.value = st.seed; run("reroll"); } }, `Re-roll (${L.rerollsLeft(ctx.S.p.image_jobs, target)} left)`);
    const refresh = h("button", { onclick: async () => { await ctx.serverAction("/cs/api/image/refresh", {}); } }, "Refresh");
    const fixes = step === "cast" ? null : h("div", { cls: "csx-row" }, h("span", { cls: "csx-dim" }, "Fix (editing first): "),
      ["palette_snap", "relight", "reproject"].map((t) => h("button", { disabled: !asset, onclick: async () => {
        const extraArgs = t === "relight" ? { look: (await ctx.promptBox("Relight", "night, storm or dawn?")) || "night" } : t === "reproject" ? { yaw: +(await ctx.promptBox("Reproject", "yaw degrees (right +)") || 10) } : {};
        if (!(await typed(ctx, "Fix tool", `${t.replace("_", " ")} on the newest version of ${target}. CPU only, no model. Saved as a new version.`))) return;
        const j = await ctx.serverAction("/cs/api/image/fix_cpu", { target, tool: t, confirm: L.CONFIRM, world: ids.world, standpoint: ids.standpoint, ...extraArgs });
        if (j.ok) ctx.toast(`Saved v${j.version.version}`, "pass");
      } }, t.replace("_", " "))),
      h("span", { cls: "csx-dim" }, " · seam fix, identity touch-up and fill run as masked edits with Mage-Flow-Edit-Turbo (pick it above)."));
    draw();
    box.replaceChildren(h("h4", {}, opts.title || "Generate (local)"), h("div", { cls: "csx-row" }, "Engine ", sel, " seed ", seed, extra), info, h("div", { cls: "csx-row" }, go, rr, refresh), fixes, versions);
  });
  return box;
}

export function profilePanel(ctx, loc, sp) {
  const { h } = ctx;
  const box = h("div", { cls: "csx-panel csx-profile" }, h("h3", {}, `Reference analysis · ${loc.name || loc.id} / ${sp || "-"}`));
  if (!sp) { box.append(h("div", { cls: "csx-dim" }, "Pick a standpoint with a set frame.")); return box; }
  const q = `name=${encodeURIComponent(ctx.S.name || "")}&world=${encodeURIComponent(loc.id)}&standpoint=${encodeURIComponent(sp)}`;
  const body = h("div", { cls: "csx-dim" }, "loading…");
  box.append(body);
  ctx.GET("/cs/api/profile/status?" + q).then((j) => {
    if (!j.ok) return body.replaceChildren(j.error || "error");
    const a = j.active;
    const over = h("div", { cls: "csx-row csx-slots" });
    if (a) for (const k of ["light", "masks", "depth", "palette"]) over.append(h("div", { cls: "csx-slot" }, h("div", { cls: "csx-slot-label" }, k), h("img", { src: `${ctx.apiBase ? ctx.apiBase() : "/api"}/cs/api/profile/overlay?${q}&version=${a.version}&kind=${k}`, style: { maxWidth: "200px" }, onerror: (ev) => { ev.target.replaceWith(h("div", { cls: "csx-empty" }, "n/a")); } })));
    const analyse = h("button", { cls: "csx-primary", onclick: async () => {
      const dev = j.gpu_ready ? "GPU (DA3 + MoGe-2 + SAM 3.1 + Qwen3.5 VLM, ~1-2 min) then GeoCalib on CPU" : "CPU (DA3-small, MoGe-2, GeoCalib, Florence-2, SAM 2.1; several minutes, low priority)";
      const t = await ctx.promptBox("Analyse reference", `Measure ${sp}'s set frame with ${dev}.\nResults become a NEW unlocked profile version. Type ANALYSE:`);
      if (t !== "ANALYSE") return ctx.toast("not started");
      const r = await ctx.serverAction("/cs/api/profile/analyse", { world: loc.id, standpoint: sp, confirm: "ANALYSE", client_id: ctx.clientId });
      if (r.ok) ctx.toast("Analysis started. Click Finish when it is done.", "pass");
    } }, a ? "Analyse again…" : "Analyse…");
    const last = (j.jobs || []).filter((x) => x.status === "running").pop();
    const finish = last ? h("button", { onclick: async () => { const r = await ctx.serverAction("/cs/api/profile/finish", { world: loc.id, job: last.id }); if (r.ok && r.waiting) ctx.toast("Still running.", "info"); else if (r.ok) ctx.toast(`Profile v${r.profile.version} written`, "pass"); } }, "Finish") : null;
    const lock = a && !a.locked ? h("button", { onclick: async () => { const t = await ctx.promptBox("Lock profile", `Lock profile v${a.version}? Prompts, keyframes and checks then use it. Type LOCK:`); if (t !== "LOCK") return; await ctx.serverAction("/cs/api/profile/lock", { world: loc.id, standpoint: sp, version: a.version, confirm: "LOCK" }); } }, "Lock profile…") : null;
    const sum = a ? h("div", {}, h("span", { cls: "csx-pill " + (a.locked ? "csx-pass" : "csx-warn") }, a.locked ? `🔒 profile v${a.version}` : `profile v${a.version} (not locked)`),
      " palette ", ...(a.summary?.hex || []).map((x) => h("span", { cls: "csx-swatch", style: { background: x }, title: x }, " ")),
      ` · warm sources ${a.summary?.warm_count ?? "?"} · hfov ${a.summary?.hfov_deg ?? "?"}° · ${a.summary?.disagreements ?? 0} disagreement(s) · ${(a.summary?.analyzers || []).join(", ")}`,
      a.sentence ? h("div", { cls: "csx-small" }, "Prompt line: " + a.sentence) : null) : h("div", { cls: "csx-dim" }, "No profile yet. Analyse the locked set frame to measure palette, light, camera and layout.");
    body.replaceChildren(sum, h("div", { cls: "csx-row" }, analyse, finish, lock, j.cpu?.busy ? h("span", { cls: "csx-dim" }, "CPU analysis running…") : null), over);
  });
  return box;
}

export function checkPanel(ctx) {
  const { h } = ctx;
  const out = h("div", {});
  const run = h("button", { onclick: async () => {
    const j = await ctx.POST("/cs/api/profile/check_all", { name: ctx.S.name });
    if (!j.ok) return ctx.toast(j.error, "fail");
    out.replaceChildren(...j.rows.map((r) => { const c = L.profileRowsSummary(r.rows); return h("div", { cls: "csx-card" },
      h("div", { cls: "csx-row" }, h("b", {}, `${r.target} v${r.version}`), h("span", { cls: "csx-pill " + L.badgeClass(r.verdict === "pass" ? "green" : r.verdict === "warn" ? "amber" : "red") }, r.verdict), ` ${c.pass} pass · ${c.warn} warn · ${c.fail} fail (profile v${r.profile_version ?? "-"}${r.locked ? " 🔒" : ""})`),
      h("table", { cls: "csx-small" }, (r.rows || []).map((x) => h("tr", {}, h("td", {}, x.metric), h("td", {}, String(x.value)), h("td", {}, x.verdict), h("td", {}, x.verdict !== "pass" && x.fix ? `fix: ${x.fix.replace("_", " ")}` : "")))));
    }));
    if (!j.rows.length) out.replaceChildren(h("div", { cls: "csx-dim" }, "No generated World or Frames versions yet."));
  } }, "Check images against world profiles");
  return h("div", { cls: "csx-panel" }, h("h3", {}, "World profile checks (warn only; nothing regenerates)"), run, out);
}
