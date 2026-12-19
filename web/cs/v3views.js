// v3 panels used by the main app: undo/redo + snapshots, "still to create" banners, Scene blocking
// on the World map, the Frames/Animate hard stop, the consistency score, video engines, editor export.
import { iconEl, icon } from "./icons.js";
import * as OL from "./outline_logic.js";
import { refChip } from "./outline.js";
import { renderAnimatic } from "./animatic.js";

// ---------------------------------------------------------------- undo / redo / snapshots
export function historyButtons(ctx) {
  const { h, hist } = ctx;
  const u = h("button", { cls: "csx-icon-btn", "aria-label": "Undo", title: hist.canUndo() ? `Undo ${hist.nextUndoLabel()} (Ctrl+Z)` : "Nothing to undo", disabled: !hist.canUndo(), onclick: ctx.undo }, iconEl("undo-2"));
  const r = h("button", { cls: "csx-icon-btn", "aria-label": "Redo", title: hist.canRedo() ? `Redo ${hist.nextRedoLabel()} (Ctrl+Shift+Z)` : "Nothing to redo", disabled: !hist.canRedo(), onclick: ctx.redo }, iconEl("redo-2"));
  const snap = h("button", { title: "Save a named copy of the project, or go back to one", onclick: () => openSnapshots(ctx) }, iconEl("bookmark"), "Snapshots");
  return [u, r, snap];
}

export async function openSnapshots(ctx) {
  const { h, S } = ctx;
  const bg = h("div", { cls: "csx-modal-bg" });
  const close = () => bg.remove();
  const label = h("input", { placeholder: "Before the new ending", "aria-label": "Snapshot name", style: { flex: "1" } });
  const list = h("div", { cls: "csx-snaplist" }, "Loading…");
  const draw = async () => {
    const j = await ctx.GET(`/cs/api/snapshots?name=${encodeURIComponent(S.name)}`);
    list.innerHTML = "";
    const items = (j.snapshots || []);
    if (!items.length) { list.append(h("div", { cls: "csx-dim" }, "No snapshots yet.")); return; }
    for (const s of items) {
      list.append(h("div", { cls: "csx-snap" }, h("b", {}, s.label || s.file), h("span", { cls: "csx-dim" }, `${String(s.made || "").replace("T", " ").slice(0, 16)} · ${s.scenes} scenes · ${s.shots} shots`), h("span", { cls: "csx-spacer" }),
        h("button", { onclick: async () => {
          const r = await ctx.POST("/cs/api/snapshots/load", { name: S.name, file: s.file });
          if (!r.ok) return ctx.toast(r.error, "fail");
          if (!(await ctx.confirmBox("Go back to this snapshot", `Load "${s.label || s.file}" into the app?\n\nYour current work stays one Undo away, and the file is only written when you Save.`, "Load snapshot"))) return;
          ctx.replaceProject(r.project, `snapshot ${s.label || s.file}`);
          close();
        } }, "Load")));
    }
  };
  bg.append(h("div", { cls: "csx-modal", role: "dialog", "aria-label": "Snapshots" },
    h("h3", {}, "Snapshots"),
    h("p", { cls: "csx-lede" }, "A snapshot is a named copy of the whole project, kept next to it in a snapshots folder. Undo keeps the last 50 changes while the app is open; snapshots last."),
    h("div", { cls: "csx-row" }, label, h("button", { cls: "csx-primary", onclick: async () => {
      const r = await ctx.POST("/cs/api/snapshots/save", { name: S.name, project: S.p, label: label.value.trim() || "snapshot" });
      if (!r.ok) return ctx.toast(r.error, "fail");
      label.value = ""; ctx.toast("Snapshot saved", "pass", 1800); draw();
    } }, iconEl("bookmark"), "Save snapshot")),
    list,
    h("div", { cls: "csx-row csx-right" }, h("button", { onclick: close }, "Close"))));
  bg.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  document.body.append(bg); label.focus(); draw();
}

// ---------------------------------------------------------------- still to create (Cast / World)
export function waitingBanner(ctx, kind) {
  const { h, S } = ctx;
  const w = OL.waiting(S.p);
  const list = (kind === "cast" ? w.cast : w.places);
  if (!list.length) return null;
  const missing = list.filter((e) => !e.bindable), bindable = list.filter((e) => e.bindable);
  return h("div", { cls: "csx-panel csx-waiting", role: "region", "aria-label": kind === "cast" ? "Characters to create" : "Places to build" },
    h("h3", {}, kind === "cast" ? "To create" : "To build"),
    h("p", { cls: "csx-lede" }, kind === "cast" ? "These people are in your outline or shots but have no Cast card yet. Frames wait for them." : "These places are in your outline or shots but are not built in World yet. Frames wait for them."),
    h("div", { cls: "csx-chiprow" }, list.map((e) => h("span", { title: `Used in ${[...e.scenes.map((x) => "scene " + x), ...e.shots].join(", ")}` }, refChip(ctx, e.ref, kind === "cast" ? "cast" : "place")))),
    bindable.length ? h("div", { cls: "csx-row" }, h("span", { cls: "csx-dim" }, `${bindable.length} already match${bindable.length === 1 ? "es" : ""} a card.`),
      h("button", { onclick: () => ctx.bindNow() }, "Link them now")) : null,
    missing.length ? null : null);
}

// ---------------------------------------------------------------- hard stop for Frames / Animate
export function holdBanner(ctx, s, step) {
  const { h, S } = ctx;
  const waits = OL.shotWaits(S.p, s);
  if (!waits.length) return null;
  const cast = (s.cast || []).map((c) => (typeof c === "object" ? c.id : c)).filter((r) => OL.refState(S.p, r, "cast").state === "missing");
  const place = s.location && OL.refState(S.p, s.location, "place").state === "missing" ? s.location : null;
  return h("div", { cls: "csx-hold", role: "alert" },
    h("span", { html: icon("circle-alert", 18) }),
    h("div", {}, h("b", {}, `${s.id} waits for ${waits.join(", ")}.`),
      h("div", { cls: "csx-dim" }, `${step} needs every person in Cast and the place in World, so the frame and the video know exactly who and where. Nothing can be made for this shot until then.`),
      h("div", { cls: "csx-chiprow" }, cast.map((r) => refChip(ctx, r, "cast")), place ? refChip(ctx, place, "place") : null)));
}

// ---------------------------------------------------------------- Scene blocking on the World map
export function scenesAt(p, loc) {
  return (p.scenes || []).filter((sc) => sc.needs && OL.resolveLocation(p, sc.needs.location) === loc.id);
}

export function blockingPanel(ctx, loc, redraw) {
  const { h, S } = ctx;
  const p = S.p;
  const scenes = scenesAt(p, loc);
  loc.lens_profile = loc.lens_profile || { default_mm: 35, min_mm: 18, max_mm: 85 };
  const lens = h("div", { cls: "csx-row" }, h("span", { cls: "csx-dim" }, "Lenses this place allows (mm)"),
    ctx.field("usual", ctx.inp(loc.lens_profile, "default_mm", { type: "number" })), ctx.field("widest", ctx.inp(loc.lens_profile, "min_mm", { type: "number" })), ctx.field("longest", ctx.inp(loc.lens_profile, "max_mm", { type: "number" })));
  if (!scenes.length) {
    return h("div", { cls: "csx-panel" }, h("h3", {}, "Scene blocking"),
      h("p", { cls: "csx-lede" }, "No scene happens here yet. In Outline, set a scene's place to this location, then mark where each person stands. The planner uses the marks to keep everyone on the same side of the screen."), lens);
  }
  const sc = scenes.find((x) => String(x.id) === String(S.sel.blockScene)) || scenes[0];
  S.sel.blockScene = sc.id;
  sc.blocking = sc.blocking || {};
  const refs = [...(sc.needs.cast || [])];
  const keyFor = (r) => { const id = OL.resolveCast(p, r); return id && sc.blocking[id] ? id : (sc.blocking[r] ? r : (id || r)); };
  const lmOpts = [h("option", { value: "" }, "Snap to a landmark…"), ...(loc.landmarks || []).map((l) => h("option", { value: l.id }, `${l.id} ${l.name || ""}`))];
  const rows = refs.map((r, k) => {
    const key = keyFor(r);
    const xy = sc.blocking[key] || null;
    const xin = h("input", { type: "number", step: 0.1, value: xy ? xy[0] : "", placeholder: "x", "aria-label": `${OL.phName(r)} x metres east`, style: { width: "5em" } });
    const yin = h("input", { type: "number", step: 0.1, value: xy ? xy[1] : "", placeholder: "y", "aria-label": `${OL.phName(r)} y metres north`, style: { width: "5em" } });
    const set = (x, y) => { sc.blocking[key] = [Math.round(x * 10) / 10, Math.round(y * 10) / 10]; ctx.dirty(); redraw(); };
    xin.addEventListener("change", () => xin.value !== "" && yin.value !== "" && set(+xin.value, +yin.value));
    yin.addEventListener("change", () => xin.value !== "" && yin.value !== "" && set(+xin.value, +yin.value));
    const snap = h("select", { "aria-label": `Snap ${OL.phName(r)} to a landmark`, onchange: () => { const l = loc.landmarks.find((x) => x.id === snap.value); if (l && l.xy) { set(l.xy[0] + 0.6, l.xy[1]); ctx.render(); } } }, lmOpts.map((o) => o.cloneNode(true)));
    const placeBtn = h("button", { cls: S.sel.placing === key ? "csx-on" : "", title: "Then click the map", onclick: () => { S.sel.placing = S.sel.placing === key ? null : key; ctx.render(); } }, S.sel.placing === key ? "Click the map…" : "Place on map");
    return h("div", { cls: "csx-row csx-blockrow" }, h("span", { cls: "csx-markdot", style: { background: MARK[k % MARK.length] } }, OL.phName(r).slice(0, 1).toUpperCase()),
      refChip(ctx, r, "cast", { create: true }), xin, yin, snap, placeBtn,
      xy ? h("button", { cls: "csx-ghost", "aria-label": `Clear ${OL.phName(r)}`, onclick: () => { delete sc.blocking[key]; ctx.dirty(); ctx.render(); } }, iconEl("x", 12)) : null);
  });
  const lookOpts = [h("option", { value: "" }, "Nothing in particular"), ...refs.map((r) => h("option", { value: r }, OL.phName(r))), ...(loc.landmarks || []).map((l) => h("option", { value: l.id }, `${l.name || l.id} (landmark)`))];
  const look = h("select", { "aria-label": "Looks at", onchange: () => { sc.look_at = look.value; ctx.dirty(); redraw(); } }, lookOpts);
  look.value = sc.look_at || "";
  const ax = OL.sceneAxis(p, sc);
  return h("div", { cls: "csx-panel" }, h("h3", {}, "Scene blocking"),
    h("p", { cls: "csx-lede" }, "Mark where each person stands (metres; x east, y north). The dashed line between the first two is the line of action: cameras stay on one side so left and right never swap."),
    scenes.length > 1 ? h("div", { cls: "csx-row" }, "Scene ", h("select", { onchange: (e) => { S.sel.blockScene = e.target.value; ctx.render(); } }, scenes.map((x) => h("option", { value: x.id, selected: x === sc }, `${x.id} · ${x.slug || x.title || ""}`)))) : h("div", { cls: "csx-dim" }, `Scene ${sc.id} · ${sc.slug || sc.title || ""}`),
    rows.length ? rows : h("div", { cls: "csx-dim" }, "This scene has nobody in it yet. Add people in Outline."),
    refs.length === 1 ? h("div", { cls: "csx-row" }, ctx.field(`${OL.phName(refs[0])} looks at`, look)) : null,
    h("div", { cls: "csx-dim" }, ax ? `Line of action: (${ax.a.join(", ")}) to (${ax.b.join(", ")})${ax.derived ? ", from the marks" : ", set by hand"}.` : "No line of action yet: mark two people (or one person and what they look at)."),
    lens);
}

const MARK = ["#7cc4ff", "#ffb86b", "#b48cff", "#6fdc8c", "#ff7a90"];

export function drawBlocking(g, w2s, p, loc, S) {
  const sc = scenesAt(p, loc).find((x) => String(x.id) === String(S.sel.blockScene)) || scenesAt(p, loc)[0];
  if (!sc) return;
  const bl = sc.blocking || {};
  const ax = OL.sceneAxis(p, sc);
  if (ax) {
    const [ax0, ay0] = w2s(...ax.a), [bx0, by0] = w2s(...ax.b);
    const dx = bx0 - ax0, dy = by0 - ay0, L = Math.hypot(dx, dy) || 1, ux = dx / L, uy = dy / L;
    g.save(); g.setLineDash([8, 6]); g.strokeStyle = "rgba(255,120,140,.9)"; g.lineWidth = 2;
    g.beginPath(); g.moveTo(ax0 - ux * 2000, ay0 - uy * 2000); g.lineTo(bx0 + ux * 2000, by0 + uy * 2000); g.stroke(); g.restore();
    g.fillStyle = "rgba(255,160,175,.95)"; g.font = "12px sans-serif";
    const mx = (ax0 + bx0) / 2, my = (ay0 + by0) / 2;
    g.fillText("line of action", mx + uy * 10 + 4, my - ux * 10);
  }
  const refs = [...((sc.needs && sc.needs.cast) || [])];
  refs.forEach((r, k) => {
    const id = OL.resolveCast(p, r);
    const xy = bl[r] || (id && bl[id]);
    if (!xy) return;
    const [sx, sy] = w2s(...xy);
    g.fillStyle = MARK[k % MARK.length]; g.beginPath(); g.arc(sx, sy, 9, 0, 7); g.fill();
    g.fillStyle = "#0b0e12"; g.font = "bold 11px sans-serif"; g.fillText(OL.phName(r).slice(0, 1).toUpperCase(), sx - 4, sy + 4);
    g.fillStyle = "#e9edf3"; g.font = "12px sans-serif"; g.fillText(OL.phName(r), sx + 12, sy + 4);
  });
}

// ---------------------------------------------------------------- consistency (Check step)
export function consistencyPanel(ctx) {
  const { h, S } = ctx;
  const box = h("div", { cls: "csx-panel" }, h("h3", {}, "Same face? (optional)"), h("div", { cls: "csx-dim" }, "Checking…"));
  const draw = async () => {
    const st = await ctx.GET("/cs/api/consistency/status");
    box.innerHTML = "";
    box.append(h("h3", {}, "Same face? (optional)"),
      h("p", { cls: "csx-lede" }, "Compares each person in a shot with their Cast reference images and gives a rough score. Runs on the processor (CPU), never the graphics card, and only when ComfyUI's queue is empty."));
    if (st.missing_packages && st.missing_packages.length) { box.append(h("div", { cls: "csx-warn" }, st.message)); return; }
    if (!st.installed) {
      box.append(h("p", {}, `Needs a small model: ${st.model} (${st.approx_mb} MB, ${st.licence} licence). It is downloaded once, only when you click Install, into ComfyUI's models folder.`),
        h("button", { onclick: async () => {
          if (!(await ctx.confirmBox("Install the face check model", `Download ${st.model} (about ${st.approx_mb} MB) from Hugging Face into\n${st.dir}\n\nThis is the only download. Nothing else changes.`, "Download"))) return;
          box.append(h("div", { cls: "csx-dim" }, "Downloading…"));
          const r = await ctx.POST("/cs/api/consistency/install", { confirm: "DOWNLOAD" });
          if (!r.ok) ctx.toast(r.error, "fail", 9000); else ctx.toast("Installed", "pass");
          draw();
        } }, iconEl("download"), "Install"));
      return;
    }
    const out = h("div", {});
    const run = h("button", { cls: "csx-primary", onclick: async () => {
      if (S.dirty && !(await ctx.save({ quiet: true }))) return;
      run.disabled = true; out.textContent = "Scoring on the CPU…";
      const r = await ctx.POST("/cs/api/consistency/score", { name: S.name });
      run.disabled = false; out.innerHTML = "";
      if (!r.ok) { out.append(h("div", { cls: "csx-warn" }, r.error)); return; }
      const v = (x) => h("span", { cls: "csx-" + (x === "pass" ? "pass" : x === "warn" ? "warn" : x === "fail" ? "fail" : "dim") }, x);
      out.append(ctx.table(["shot", "person", "score", "verdict"], r.rows.flatMap((row) => row.people.length ? row.people.map((pp) => [row.shot, pp.name, pp.score == null ? "-" : pp.score.toFixed(2), v(pp.verdict)]) : [[row.shot, "-", "-", h("span", { cls: "csx-dim" }, row.status)]])),
        h("div", { cls: "csx-dim" }, `${r.note} Pass at ${r.thresholds.pass}, look closer below ${r.thresholds.warn}.`));
    } }, iconEl("scan-eye"), "Score all shots");
    box.append(h("div", { cls: "csx-row" }, run, h("span", { cls: "csx-dim" }, `Model: ${st.model} (${st.licence}) · CPU`)), out);
  };
  draw();
  return box;
}

// ---------------------------------------------------------------- video engines (Settings)
export function enginesPanel(ctx) {
  const { h, S } = ctx;
  const box = h("div", { cls: "csx-panel" }, h("h3", {}, "Video engines"), h("div", { cls: "csx-dim" }, "Loading…"));
  (async () => {
    const j = await ctx.GET("/cs/api/engines");
    box.innerHTML = "";
    const st = S.p.settings;
    const have = new Set((st.models || []).map((m) => m.id));
    box.append(h("h3", {}, "Video engines"),
      h("p", { cls: "csx-lede" }, `MiniMax H3 is built in and stays the default. Other models plug in through your own ComfyUI workflow: export it with "Save (API)", put {{PROMPT}} and {{START_IMAGE}} where the prompt and start image go, and drop the file in ${j.dir}.`),
      ctx.table(["engine", "lengths", "fps", "workflow file", ""], (j.catalog || []).map((e) => {
        const m = (st.models || []).find((x) => x.id === e.id);
        const remote = e.engine === "storymem";
        const wf = remote ? h("span", { cls: "csx-pill csx-fail", title: e.licence || "" }, "test only, non-commercial") : m ? h("select", { "aria-label": `Workflow for ${e.label}`, onchange: (ev) => { m.workflow_file = ev.target.value; ctx.dirty(); } },
          h("option", { value: "" }, j.workflows.length ? "Pick a file" : "No files yet"), (j.workflows || []).map((f) => h("option", { value: f, selected: m.workflow_file === f }, f))) : h("span", { cls: "csx-dim" }, e.builtin ? "built in" : "-");
        return [h("b", {}, e.label), e.builtin ? "H3 rules" : `${e.min_shot_s}-${e.max_shot_s} s`, e.fps || "", e.builtin ? h("span", { cls: "csx-dim" }, "built in") : wf,
          e.builtin || have.has(e.id) ? h("span", { cls: "csx-pill csx-pass" }, e.builtin ? "default" : "added")
            : h("button", { onclick: () => { const { engine, label, ...rest } = e; st.models.push({ ...rest, id: e.id, label, engine: remote ? "storymem" : "template" }); ctx.dirty(); ctx.render(); } }, iconEl("plus"), "Add")];
      })),
      h("div", { cls: "csx-dim" }, "Adding an engine only adds it to this list. Nothing is downloaded and nothing runs until you queue a shot yourself."));
  })();
  return box;
}

// ---------------------------------------------------------------- Export step: animatic | video | editor
export function renderExport(body, ctx, videoView) {
  const { h, S } = ctx;
  const tab = S.sel.exportTab || "animatic";
  const tabs = h("div", { cls: "csx-subtabs", role: "tablist" },
    [["animatic", "film", "Animatic"], ["video", "clapperboard", "Final video"], ["editor", "table-2", "Editor timeline"]].map(([k, ic, l]) =>
      h("button", { cls: tab === k ? "csx-on" : "", role: "tab", "aria-selected": tab === k ? "true" : "false", onclick: () => { S.sel.exportTab = k; ctx.render(); } }, iconEl(ic), l)));
  body.append(h("div", { cls: "csx-row", style: { marginBottom: "12px" } }, tabs));
  if (tab === "video") return videoView(body);
  if (tab === "editor") return editorTab(body, ctx);
  return animaticTab(body, ctx);
}

function animaticTab(body, ctx) {
  const { h, S } = ctx;
  const host = h("div", { cls: "csx-panel" }, h("div", { cls: "csx-dim" }, "Building the animatic…"));
  const result = h("div", {});
  body.append(host, result);
  (async () => {
    const j = await ctx.POST("/cs/api/animatic/plan", { name: S.name, project: S.p });
    host.innerHTML = "";
    if (!j.ok) return host.append(h("div", { cls: "csx-fail" }, j.error));
    host.append(h("h3", {}, "Animatic"), h("p", { cls: "csx-lede" }, "Your shots as still pictures, each held for its planned length, with your temp audio and subtitles. A quick way to feel the timing before anything is animated."));
    const player = renderAnimatic(host, ctx, j);
    const name = h("input", { value: (String(S.p.title || "project").replace(/[^A-Za-z0-9_-]+/g, "_").slice(0, 40) || "project") + "_animatic", "aria-label": "File name" });
    name.id = "csx-anim-name";
    host.append(h("div", { cls: "csx-row" }, h("label", { cls: "csx-dim", for: "csx-anim-name" }, "File name"), name,
      h("button", { cls: "csx-primary", onclick: async () => {
        player.stop();
        if (!(await ctx.confirmBox("Make the animatic MP4", `ffmpeg puts the stills, temp audio and subtitles into one MP4 on this computer.\n\nNo AI, no generation, no credits. About ${Math.round(j.total_s)} s of video.`, "Make MP4"))) return;
        if (S.dirty && !(await ctx.save({ quiet: true }))) return;
        result.innerHTML = ""; result.append(h("div", { cls: "csx-dim" }, "ffmpeg is working…"));
        const r = await ctx.POST("/cs/api/animatic/render", { name: S.name, confirm: "RENDER", audio: S.cache.animaticAudio || undefined, output_name: name.value });
        result.innerHTML = "";
        if (!r.ok) return result.append(h("div", { cls: "csx-fail" }, r.error));
        result.append(h("div", { cls: "csx-panel" }, h("div", { cls: "csx-row" }, h("b", {}, `Made ${Math.round(r.total_s)} s`), h("span", { cls: "csx-dim" }, `${r.stills} frames, ${r.cards} title cards`), h("span", { cls: "csx-spacer" }),
          h("a", { href: ctx.fileSrc(r.video_token), download: "", cls: "csx-link" }, "Download MP4"), r.srt_token ? h("a", { href: ctx.fileSrc(r.srt_token), download: "", cls: "csx-link" }, "Subtitles (.srt)") : null),
          h("video", { src: ctx.fileSrc(r.video_token), controls: true, style: { maxHeight: "50vh" } })));
      } }, iconEl("download"), "Make MP4")));
  })();
}

function editorTab(body, ctx) {
  const { h, S } = ctx;
  const fm = { edl: true, fcpxml: true, otio: true };
  const out = h("div", {});
  body.append(h("div", { cls: "csx-panel" }, h("h3", {}, "Editor timeline"),
    h("p", { cls: "csx-lede" }, "Open your cut in DaVinci Resolve, Premiere or Final Cut. Approved takes go on the timeline at their trims; shots without a take use their start frame, or leave a gap of the right length."),
    h("div", { cls: "csx-chiprow" }, [["edl", "EDL (CMX 3600)"], ["fcpxml", "FCPXML 1.9"], ["otio", "OpenTimelineIO"]].map(([k, l]) =>
      h("label", { cls: "csx-row" }, h("input", { type: "checkbox", checked: true, onchange: (e) => { fm[k] = e.target.checked; } }), l))),
    h("div", { cls: "csx-row" }, h("button", { cls: "csx-primary", onclick: async () => {
      if (S.dirty && !(await ctx.save({ quiet: true }))) return;
      const r = await ctx.POST("/cs/api/export_timeline", { name: S.name, formats: Object.keys(fm).filter((k) => fm[k]) });
      out.innerHTML = "";
      if (!r.ok) return out.append(h("div", { cls: "csx-fail" }, r.error));
      out.append(h("div", { cls: "csx-row" }, Object.entries(r.tokens).map(([k, t]) => h("a", { href: ctx.fileSrc(t), download: "", cls: "csx-link" }, `Download ${k.toUpperCase()}`))),
        h("div", { cls: "csx-dim" }, `${r.counts.video} takes, ${r.counts.still} stills, ${r.counts.gap} gaps · ${Math.round(r.total_s)} s at ${r.fps} fps${r.otio_check ? " · OTIO " + r.otio_check : ""}. In Resolve: File > Import > Timeline.`));
    } }, iconEl("download"), "Export timeline files")), out));
}
