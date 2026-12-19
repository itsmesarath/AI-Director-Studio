// AI Director Studio: the Cut. The film as its kept clips in film order: a viewer that plays through the joins,
// a timeline to scale, the clips' own sound, lanes of your own sound, and the export.
// Before the clips are made the film can be passed through on its stills: a shot with no kept clip is held on its
// approved still for its planned length, with what is said in it as captions.
// Nothing here runs an engine. Trims, joins and levels are settings; the export is ffmpeg putting kept clips in order.
import { h, icon, btn, field, seconds } from "./ui.js";
import { select } from "./library.js";
import { loudnessWord, aimWord } from "./page_logic.js";
import { follow, leftView, headAt, frameShape, sameRead, listFor, sameShot, captions, heldWord, stillLabel, exportWord, leftOutWord, exportBody, exportRow, colourLine } from "./cut_logic.js";
import { effectsPanel } from "./effects.js";
import { grading } from "./grading.js";
import { editor, thumbnail, timecode, profileMenu, cameraPanel, previewCamera } from "./timeline.js";
import { WHY_LABEL } from "./why_logic.js";

// mode: "clips" (the kept clips) or "stills" (the pass through the stills). scrollX and panelTop: how far the timeline
// and the clip panel are scrolled, kept here so that drawing the page again puts both back.
// loading: the read of the cut that is on its way, {name, rev}, or null.
const ui = { name: null, rev: null, loading: null, data: null, sel: null, at: 0, error: "", keys: null, poll: null, player: null, mode: "clips", scrollX: 0, panelTop: 0 };
export const cutState = ui;
const FPS = 24;
// A hand trim moves by one frame, finer than the half-second Story planning grid.
const cutLength = (edit) => edit.frames > 0
  ? `${Number((edit.frames / FPS).toFixed(3))} s · ${edit.frames} frames`
  : seconds(edit.seconds);
const JOINS = [["cut", "Cut", "A new shot: this clip starts from its own still."], ["motion", "Carry motion", "The clip continues the last 22 frames of the clip before."],
  ["motion_sound", "Carry motion and sound", "The clip continues the last 39 frames of the clip before, with their sound."]];
const clock = (f) => { const s = f / FPS; return `${String(Math.floor(s / 60)).padStart(2, "0")}:${(s % 60).toFixed(1).padStart(4, "0")}`; };
const sec = (title, ...kids) => h("section", { cls: "ads-sec" }, title ? h("p", { cls: "t-meta" }, title) : null, kids);
const signed = (n) => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n);

// The join between a shot and the clip before it. Used here and in the Board's inspector.
export function joinControl(ctx, sh) {
  const { S, post, reload, toast } = ctx, order = S.data.project.scenes.flatMap((sc) => sc.shots);
  if (order[0] === sh.id) return h("p", { cls: "t-body dim" }, "The first shot of the film starts from its still.");
  const prev = order[order.indexOf(sh.id) - 1], cur = JOINS.find((j) => j[0] === sh.join) || JOINS[0];
  const set = async (join) => {
    if (join === sh.join) return;
    try { await post("/ads/api/shot/join", { name: S.name, id: sh.id, join }); await reload(); toast(`${sh.id}: ${JOINS.find((j) => j[0] === join)[1].toLowerCase()} from ${prev}`); }
    catch (e) { toast(e.message, "bad"); }
  };
  return [h("div", { cls: "ads-seg", role: "group", "aria-label": `Join between ${prev} and ${sh.id}` }, JOINS.map(([id, label]) =>
    h("button", { type: "button", "aria-pressed": String(sh.join === id), onclick: () => set(id) }, label))),
  h("p", { cls: "t-meta", style: { marginTop: "8px" } }, cur[2].replace("the clip before", prev))];
}

// A read of the cut belongs to the film and the revision it was asked for. While it is on its way another film can
// be opened: that film's read is then the one awaited, and the first film's answer, when it comes, is dropped. (It
// used to be kept under the name of the film on the page, and a second film at the same revision was never read.)
async function load(ctx) {
  const { S, get } = ctx, mine = { name: S.name, rev: S.data.project.rev };
  if (sameRead(ui.loading, mine)) return;
  ui.loading = mine;
  let data = null, error = "";
  try { data = await get("/ads/api/cut?name=" + encodeURIComponent(mine.name)); }
  catch (e) { error = e.message || "The server did not answer."; }
  if (ui.loading !== mine) return;  // another read took its place (another film, or this film changed again): this answer is not shown
  ui.loading = null;
  if (S.name !== mine.name) return;  // the film was left while its cut was being read
  // a read that failed is not read again by itself (that would ask a stopped server without pause): the page says so,
  // and Read the cut again reads it once more
  if (data) { ui.data = data; ui.error = ""; } else ui.error = error;
  ui.name = mine.name; ui.rev = mine.rev;
  if (S.tab === "cut") ctx.renderWork();
  if (ui.data?.export?.state === "running") watchExport(ctx);
}

// While the film is being written the page reads how far it is, once a second. A read that fails says so in place of
// the per cent and is read again on the next tick; after a minute of failed reads the page stops asking and says how
// to look again. These are reads only: the export itself is on the server and is never started twice.
const EXPORT_READS = 60;
function watchExport(ctx) {
  if (ui.poll) return;
  let fails = 0, busy = false;
  const stop = () => { clearInterval(ui.poll); ui.poll = null; };
  ui.poll = setInterval(async () => {
    const { S, get, toast } = ctx;
    if (S.view !== "app" || !S.name) return stop();
    if (busy) return;
    busy = true;
    const name = S.name;
    try {
      const d = await get("/ads/api/cut?name=" + encodeURIComponent(name));
      if (S.name !== name) return stop();
      fails = 0;
      const was = ui.data?.export?.state;
      ui.data = d; ui.error = "";  // the cut was just read: what is shown is not old any more
      const bar = S.root.querySelector(".ads-export b"), txt = S.root.querySelector(".ads-export .t-meta");
      if (d.export.state === "running") { if (bar) bar.style.transform = `scaleX(${(d.export.pct || 0) / 100})`; if (txt) txt.textContent = `Writing the film · ${d.export.pct || 0}%`; return; }
      stop();
      if (was === "running") toast(d.export.state === "done" ? "The film is exported" : "The export failed. Nothing was retried.", d.export.state === "done" ? "info" : "bad");
      if (S.tab === "cut") ctx.renderWork();
    } catch (e) {
      fails += 1;
      const txt = S.root?.querySelector(".ads-export .t-meta");
      if (fails < EXPORT_READS) { if (txt) txt.textContent = "The export's progress could not be read. Reading again."; return; }
      stop();
      if (txt) txt.textContent = "The export's progress could not be read.";
      toast(`The export's progress could not be read: ${e.message} The export itself is not stopped by this. Open the Cut again to see where it stands.`, "bad");
    } finally { busy = false; }
  }, 1000);
}

// ---------------------------------------------------------------- the viewer: two video elements, so a join plays without a gap
// A still (the pass through the stills) is a picture in front of the two videos, held for its length and timed by the
// clock, since it has nothing of its own to play. A carried shot with no still holds one frame of the clip before:
// that is a video cued on the frame and never played.
function makePlayer(ctx, el, onTime, lines, grade) {
  const vids = [0, 1].map(() => h("video", { playsinline: true, preload: "auto", cls: "ads-cut-video", "aria-label": "The film" }));
  const pic = h("img", { cls: "ads-cut-video ads-cut-still", alt: "" });
  const clips = el.clips;
  const mix = h("audio", {preload:"auto"});
  const sync = (f, play) => {
    if (!mix.src) return;
    if (Math.abs(mix.currentTime - f/FPS) > 0.085 || !playing) mix.currentTime = f/FPS;
    if (play && mix.paused) mix.play().catch(()=>{});
  };
  const paint = f => {
    const c = clips[idx];
    if (c?.video) {
      const from = c.still ? c.held_from : c.shot;
      previewCamera(vids[cur],clips,idx,f,lines[from] ? "url(#ads-match-"+from+")" : "");
      grade.paint(vids[cur],from,Math.floor(f),c);
    } else {
      grade.canvas.classList.remove("on");
    }
    sync(f,playing);
  };
  let cur = 0, idx = 0, playing = false, raf = 0, since = 0, into = 0;
  const now = () => (typeof performance !== "undefined" ? performance.now() : Date.now());
  const gain = (c) => Math.max(0, Math.min(1, Math.pow(10, (c.level_db || 0) / 20)));
  const cue = (v, i, frame) => {
    const c = clips[i];
    if (!c || !c.video) { v.removeAttribute("src"); v.dataset.i = ""; return; }
    if (v.dataset.i !== String(i)) { v.src = ctx.media(c.file); v.dataset.i = String(i); }
    const from = c.still ? c.held_from : c.shot, at = c.still ? c.at_f : frame != null ? frame : c.in_f;
    v.volume = c.still || c.audio === false ? 0 : gain(c);
    v.style.filter = lines[from] ? `url(#ads-match-${from})` : "";  // the scene's colour match, shown as the export will make it
    try { v.currentTime = at / FPS + 0.001; } catch (e) { /* set again once it has loaded */ }
    v.onloadedmetadata = () => { v.currentTime = at / FPS + 0.001; };
  };
  const front = () => {
    const c = clips[idx], still = !!c && !!c.still && !c.video;
    if (still) { const src = ctx.media(c.file, 960); if (pic.getAttribute("src") !== src) pic.setAttribute("src", src); }
    pic.classList.toggle("on", still);
    vids[cur].classList.toggle("on", !still); vids[1 - cur].classList.remove("on");
  };
  // Entry i comes to the front, `off` frames into it. `swap`: the film ran into it, so the video cued ahead of time takes over without a gap.
  const show = (i, off, swap) => {
    const c = clips[i];
    idx = i; into = off; since = now();
    vids.forEach((v) => v.pause());
    if (c.video) { if (swap && vids[1 - cur].dataset.i === String(i)) cur = 1 - cur; else cue(vids[cur], i, c.in_f + off); }
    cue(vids[1 - cur], i + 1); front();
    if (playing && !c.still) vids[cur].play().catch(() => {});
  };
  const seek = (filmFrame, back) => {
    if (!clips.length) return;
    const f = Math.max(0, Math.min(el.frames - 1, Math.round(filmFrame)));
    const i = Math.max(0, clips.findIndex((c) => f < c.start_f + c.frames));
    show(i, f - clips[i].start_f, false);
    ui.at = f; onTime(f, idx, undefined, back);
  };
  const tick = () => {
    if (!vids[0].isConnected) { mix.pause(); playing = false; return; }
    const c = clips[idx], v = vids[cur];
    // how far into this entry the film is: a clip by its own video, a still by the clock
    const f = c.still ? into + ((now() - since) / 1000) * FPS : v.ended ? c.frames : v.currentTime * FPS - c.in_f;
    if (f >= c.frames - 0.5) {
      if (clips[idx + 1]) { show(idx + 1, 0, true); ui.at = clips[idx].start_f; onTime(ui.at, idx); }
      else { pause(); seek(0, true); return; }  // the film's end: back to its start, and the page is told so
    } else { ui.at = c.start_f + Math.max(0, Math.min(c.frames - 1, f)); onTime(ui.at, idx); }
    if (playing) raf = requestAnimationFrame(tick);
  };
  const play = () => {
    if (playing || !clips.length) return;
    const c = clips[idx];
    playing = true; into = Math.max(0, ui.at - c.start_f); since = now();  // a still counts on from where the playhead stands
    if (!c.still) vids[cur].play().catch(() => {});
    raf = requestAnimationFrame(tick); onTime(ui.at, idx, true);
  };
  const pause = () => { mix.pause(); playing = false; cancelAnimationFrame(raf); vids.forEach((v) => v.pause()); onTime(ui.at, idx, false); };
  const repaint = () => paint(ui.at);
  vids.forEach(v=>{v.onseeked = v.onloadeddata = ()=>{if(v===vids[cur] && v.isConnected) repaint();};});
  return { clips, repaint, vids, pic, mix, paint, seek, play, pause, toggle: () => (playing ? pause() : play()), get playing() { return playing; }, get index() { return idx; } };
}

// ---------------------------------------------------------------- the page
export function cutView(ctx) {
  const { S, post, reload, toast, dialog, media } = ctx, d = S.data, p = d.project;
  // another film: nothing of the film before is shown under its name, from this moment on
  if (ui.name !== S.name) Object.assign(ui, { name: S.name, data: null, sel: null, at: 0, rev: null, error: "", mode: "clips", scrollX: 0, panelTop: 0 });
  if (S.previewFilm === S.name) {
    S.previewFilm = null; ui.mode = "stills"; ui.at = 0; ui.sel = null;
  }
  if (ui.rev !== p.rev) load(ctx);
  else if (ui.data?.export?.state === "running") watchExport(ctx);  // drawn again while a film is being written: go on reading how far it is
  ui.keys = null;
  const shown = ui.data ? listFor(ui.mode, ui.data) : null;  // the kept clips, or the pass through the stills
  const held = shown && shown.mode === "stills" ? shown.el.stills.length : 0;
  const head = (right) => h("div", { cls: "ads-pagehead" }, h("div", { cls: "grow" }, h("h1", { cls: "t-title" }, "Cut"),
    h("p", { cls: "t-meta" }, ui.data ? `${ui.data.edit.clips.length} of ${ui.data.edit.of} clips kept · ${cutLength(shown.el)}${held ? ` with ${held} still${held === 1 ? "" : "s"}` : ""}` : "Reading the film")), right || null);
  // The cut could not be read: say so, with one button that reads it once more. Nothing is read again by itself.
  const full = (t) => (/[.?!]$/.test(String(t).trim()) ? String(t).trim() : String(t).trim() + ".");
  // The warning stays, and the button rests, until that read has answered.
  const again = () => btn("Read the cut again", { disabled: ui.loading != null, onclick: () => { ui.rev = null; ctx.renderWork(); } });
  if (!ui.data) return h("div", { cls: "ads-page is-in" }, head(), ui.error
    ? h("div", { role: "alert", style: { display: "grid", gap: "12px", justifyItems: "start" } }, h("p", { cls: "t-body", style: { color: "var(--warn)" } }, `The cut could not be read: ${full(ui.error)}`), again())
    : h("p", { cls: "t-body dim" }, "Reading the kept clips."));
  // The cut was read before and reading it again failed (after a trim, say): what is on the page may be old. It says
  // so above everything, and the trim buttons, which count on from the numbers shown, wait for a good read.
  const stale = ui.error ? h("div", { cls: "ads-cut-stale", role: "alert", style: { display: "flex", gap: "12px", alignItems: "center", flexWrap: "wrap", margin: "0 0 16px" } },
    h("p", { cls: "t-body", style: { color: "var(--warn)", flex: "1 1 320px" } }, `The cut could not be read again: ${full(ui.error)} What is shown may be old.`), again()) : null;
  // c.edit is the film (kept clips only); c.with_stills the pass through the stills, when a shot would be shown as one.
  // `clips` are the entries of the list in view: kept clips, and in the pass the stills among them.
  const c = ui.data, film = c.edit, pass = c.with_stills || null, mode = shown.mode, el = shown.el, clips = el.clips;
  const stamp = {name:S.name, rev:c.rev, created:p.created};
  const key = JSON.stringify([stamp.name, stamp.created]);
  if (c.rev === p.rev && (ui.edits?.key !== key || ui.edits?.rev !== c.rev))
    ui.edits = {key, rev:c.rev, undo:[], redo:[]};
  const edits = ui.edits || {undo:[],redo:[]};
  const edit = async (body, direction) => {
    if (grade.dirty && (direction || !body || !("grade" in body || "vfx" in body))) return toast("Apply or revert the preview before editing the timeline.");
    if (edits.busy || !body) return;
    edits.busy = true;
    player.pause();
    try {
      const trim = body.id && !body.camera && !body.target && !("grade" in body) && !("vfx" in body) && !body.restore;
      const r = await post(trim ? "/ads/api/cut/trim" : "/ads/api/cut/timeline", {...stamp,...body});
      if (!trim && !r.saved) throw new Error("Check the shot prompts on the Board before changing this cut.");
      if (direction) edits[direction].pop();
      else edits.redo.length = 0;
      const stack = direction === "undo" ? edits.redo : edits.undo;
      if (r.undo) stack.push(r.undo);
      if (stack.length > 50) stack.shift();
      edits.rev = c.rev + 1;
      await reload();
    } catch (e) { toast(e.message,"bad"); ui.rev=null; ctx.renderWork(); }
    finally { edits.busy = false; }
  };
  const act = async (path, body, done) => { try { await post(path, { name: S.name, ...body }); await reload(); if (done) toast(done); } catch (e) { toast(e.message, "bad"); } };
  // the colour match as SVG filters, one per clip it changes: the same straight line per channel the export uses
  const col = c.colour, lines = Object.fromEntries(Object.entries(col.clips).filter(([, e]) => e.apply));

  // export: the film (kept clips), or an animatic (a still held where no clip is kept); as made, or at a film size
  const running = c.export.state === "running";
  const why = c.rev == null ? "Restart ComfyUI and reload the Studio to enable revision checks." : ui.error || ui.loading ? "Wait for the current cut before exporting." : !film.clips.length && !pass ? "There is nothing to export until a clip is kept." : !c.ffmpeg ? "ffmpeg was not found on this computer; the export needs it." : film.clips.some((x) => !x.video) ? "A kept clip is not a video file." : "";
  const startExport = () => {
    if (grade.dirty) return toast("Apply or revert the preview before exporting.");
    const sizes = c.sizes || [], want = { stills: !!pass && (mode === "stills" || !film.clips.length), size: null };
    const info = h("div", { style: { display: "grid", gap: "8px" } });
    const seg = (label, options, get, set) => h("div", { cls: "ads-seg", role: "group", "aria-label": label }, options.map(([v, text, off]) => {
      const b = h("button", { type: "button", "aria-pressed": String(get() === v), disabled: !!off, onclick: () => { set(v); sync(); } }, text);
      b._v = v;
      return b;
    }));
    const whatSeg = pass ? seg("What goes into the file", [[false, "The film: the kept clips", !film.clips.length], [true, "An animatic: a still where no clip is kept"]], () => want.stills, (v) => { want.stills = v; }) : null;
    const made = film.clips.length ? film : pass || film;
    const sizeSeg = sizes.length ? seg("Film size", [[null, `As made, ${made.width} x ${made.height}`], ...sizes.map((s) => [s, `${s.width} x ${s.height}`])], () => want.size, (v) => { want.size = v; }) : null;
    const sync = () => {
      const e = want.stills ? pass : film, size = want.size || { width: e.width, height: e.height }, out = leftOutWord(e.missing, want.stills);
      for (const [g, v] of [[whatSeg, want.stills], [sizeSeg, want.size]]) if (g) g.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b._v === v)));
      info.replaceChildren(h("p", { cls: "t-body" }, exportWord(e, size, cutLength(e))));
      if (out) info.append(h("p", { cls: "t-body", style: { color: "var(--warn)" } }, out));
      if (want.size) info.append(h("p", { cls: "t-body" }, `At ${size.width} x ${size.height} the picture is resized and cropped a little at its edges, so that nothing is squeezed. It is not made again.`));
      const graded = film.clips.filter(x=>grade.stored(x.shot));
      if (graded.length) info.append(h("p",{cls:"t-meta"}, "Cinematic grade · "+graded.map(x=>x.shot).join(", ")));
      if (Object.keys(lines).length) info.append(h("p", { cls: "t-body" }, `Colour match: ${Object.keys(lines).join(", ")} ${Object.keys(lines).length === 1 ? "is" : "are"} evened out with ${Object.keys(lines).length === 1 ? "its" : "their"} scene.`));
      info.append(h("p", { cls: "t-meta" }, `${aimWord(c.loudness)} No engine runs: the kept clips ${want.stills ? "and the stills " : ""}are put in order. The file is saved in the project, and it is written once.`));
    };
    sync();
    const captions = c.lanes.some(l=>l.kind==="voice" && l.on && l.text) ? h("input",{type:"checkbox",checked:true}) : null;
    const bg = dialog("Export the film", h("div", { style: { display: "grid", gap: "12px" } }, whatSeg, sizeSeg, profileMenu(v=>want.profile=v), captions ? h("label",{cls:"t-body"},captions," Include switchable voiceover subtitles") : null, info),
      [btn("Cancel", { onclick: () => bg.remove() }), btn("Export", { main: true, onclick: async () => { bg.remove();
        try { const r = await post("/ads/api/cut/export", { ...exportBody(S.name, want.size, want.stills), rev: c.rev, ...(captions?.checked ? {captions:true} : {}), ...(want.profile && want.profile!=="delivery" ? {profile:want.profile} : {}) }); ui.data.export = r.export; ctx.renderWork(); watchExport(ctx); }
        catch (e) { toast(e.message, "bad"); ui.rev = null; await reload(); } } })]);
  };
  const exportBox = h("div", { style: { display: "grid", gap: "4px", justifyItems: "end" } },
    running ? h("div", { cls: "ads-export" }, h("span", { cls: "bar" }, h("b", { style: { transform: `scaleX(${(c.export.pct || 0) / 100})` } })), h("span", { cls: "t-meta" }, `Writing the film · ${c.export.pct || 0}%`))
      : btn("Export the film", { main: true, icon: "film", disabled: !!why, onclick: startExport }),
    why && !running ? h("span", { cls: "ads-why" }, why) : null);

  // Kept clips, or the pass through the stills. Changing between them keeps the playhead on the shot it was on.
  const setMode = (m) => { if (m === mode) return; ui.at = sameShot(el, listFor(m, c).el, ui.at); ui.mode = m; ctx.renderWork(); };
  const modeSeg = pass ? h("div", { cls: "ads-cut-mode" }, h("div", { cls: "ads-seg", role: "group", "aria-label": "What plays" },
    [["clips", "Kept clips"], ["stills", "With stills: a still is held where no clip is kept"]].map(([id, label]) => h("button", { type: "button", "aria-pressed": String(mode === id), onclick: () => setMode(id) }, label)))) : null;

  function verification(x){
    const report=h("span",{cls:"t-meta"});
    const show=q=>{
      report.style.color=q.ok?"var(--ok)":"var(--warn)";
      report.textContent=q.ok ? `Verified · ${q.frames} frames · ${q.width} × ${q.height} · ${q.audio.toUpperCase()}${q.captions?" · Subtitles":""}` : q.issues.join(" ");
    };
    if(x.verification)show(x.verification);
    const check=btn("Check file",{quiet:true,onclick:async()=>{
      check.disabled=true;report.textContent="Decoding picture and sound…";
      try {show((await post("/ads/api/cut/verify",{name:stamp.name,file:x.file})).verification);}
      catch(e){report.textContent=e.message;report.style.color="var(--warn)";}
      finally {check.disabled=false;}
    }});
    return h("div",{cls:"tl-tools"},check,report);
  }
  const history = [c.export.state === "failed" ? h("p", { cls: "t-body", style: { color: "var(--warn)", marginTop: "16px" } }, "The last export failed: " + c.export.error) : null,
    c.exports.length ? sec("Exports", h("div", { cls: "ads-exports" }, c.exports.map((x, i) => { const loud = loudnessWord(x.loudness); return [h("div", { cls: "ads-row", style: { cursor: "default" } }, icon("film"),
      h("span", { cls: "ellipsis" }, `V${c.exports.length - i} · ${exportRow(x, x.made.replace("T", " ").slice(0, 16), cutLength(x))}`),
      h("span", { style: { display: "flex", gap: "8px" } }, h("a", { cls: "ads-btn", href: media(x.file), target: "_blank", rel: "noopener" }, "Play"),
        h("a", { cls: "ads-btn", href: media(x.file), download: x.file.split("/").pop() }, "Save a copy"))),
      verification(x),
      x.edit?.length ? h("details", { cls: "t-meta", style: { marginBottom: "6px" } },
        h("summary", { style: { cursor: "pointer" } }, "Shots and audio"),
        h("p", {}, x.edit.map((e) => e.still ? `${e.shot} · still${e.held_from ? " from " + e.held_from : ""}`
          : `${e.shot} · take ${e.take} (frames ${e.in_f}–${e.out_f - 1})`).join("  /  ")),
        x.lanes?.length ? h("p", {}, "Audio lanes · " + x.lanes.join(" / ")) : null,
        x.missing?.length ? h("p", {}, "Left out · " + x.missing.join(", ")) : null) : null,
      // an export at a film size says what was done to the picture: resized and cropped, not made again
      x.film_size?.text ? h("p", { cls: "t-meta", style: { margin: "0 0 8px" } }, x.film_size.text) : null,
      // what the written file measures (an export from before files were measured has no such line)
      loud ? h("p", { cls: "t-meta", style: { margin: "0 0 8px", color: loud.bad ? "var(--warn)" : null } }, loud.text) : null]; }))) : null];

  if (!clips.length) return h("div", { cls: "ads-page is-in" }, head(exportBox), stale,
    p.scenes?.length ? h("section", { cls: "ads-plan-strip", "aria-label": "Planned sequence" },
      h("h2", { cls: "t-card" }, "Planned sequence"),
      h("p", { cls: "t-meta" }, "Select a shot to open it on the Board. Only kept takes enter the final cut."),
      h("div", { cls: "ads-rough-track ads-scroll" }, p.scenes.flatMap(sc => sc.shots).map(id => {
        const shot = p.shots[id];
        const still = shot.still?.versions?.find(v => v.n === shot.still.approved && v.file);
        return h("button", { type: "button", title: shot.title || id, onclick: () => ctx.goTo({kind:"shot",id}) },
          still ? h("img", {src:media(still.file,240),alt:"",loading:"lazy"}) : h("span", {cls:"pending"}, shot.cuts?.[0]?.size || "—"),
          h("span", {cls:"t-mono"}, id, h("span", {}, String(shot.length_s) + " s")));
      }))) : null,
    h("div", { cls: "ads-empty" }, h("h2", { cls: "t-title" }, "The cut fills in as you keep clips"),
      h("p", { cls: "t-body" }, `No clip is kept yet. When you keep a take on the Board it takes its place on the timeline here, with its sound.`),
      pass ? h("p", { cls: "t-body" }, `${pass.stills.length} shot${pass.stills.length === 1 ? " has a still" : "s have stills"} to show. You can play the film through on its stills now, each held for its shot's planned length.`) : null,
      h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", justifyContent: "center" } },
        pass ? btn("Play through the stills", { main: true, icon: "play", onclick: () => setMode("stills") }) : null, btn("Go to the Board", { main: !pass, onclick: () => ctx.setTab("board") }))), history);

  if (!clips.some((x) => x.shot === ui.sel)) ui.sel = clips[0].shot;

  // viewer and transport
  const time = h("span", { cls: "t-mono", "aria-live": "off" }, `${clock(ui.at)} / ${clock(el.frames)}`);
  const head2 = h("span", { cls: "ads-playhead", "aria-hidden": "true" });
  const playBtn = btn("Play", { icon: "play", main: true, onclick: () => player.toggle() });
  const blocks = {};
  // what is said in a shot shown as a still, under the picture while it is held
  const caps = mode === "stills" ? h("div", { cls: "ads-cut-captions" }) : null;
  let capFor = -1, lastX = 0, catchUp = false;
  const onTime = (f, idx, state, back) => {
    time.textContent = `${clock(f)} / ${clock(el.frames)}`;
    frameTime.textContent = timecode(f)+" · 24 fps";
    player.paint(f);
    const x = (f / el.frames) * (rows.clientWidth || 0);
    head2.style.transform = `translateX(${x}px)`;
    if (state != null) { playBtn.querySelector("span").textContent = state ? "Pause" : "Play"; playBtn.querySelector("svg")?.replaceWith(icon(state ? "pause" : "play")); if (state) catchUp = true; }
    const now = clips[idx]?.shot;
    Object.entries(blocks).forEach(([sid, b]) => b.classList.toggle("is-now", sid === now));
    if (caps && idx !== capFor) {
      capFor = idx;
      caps.replaceChildren(...(clips[idx]?.still ? captions(p.shots[now]).map((w) => h("p", { cls: "t-body" }, h("span", { cls: "t-meta" }, w.who + ": "), w.text)) : []));
    }
    // While the film plays the timeline follows the playhead: when it runs out of the part that shows (or the film is
    // started with it out of view), the timeline moves on, and when the film ends and goes back to its start the
    // timeline goes back with it. A timeline you scrolled away yourself is left where you put it.
    // `at` is the playhead's place in the timeline's own scrolling content, which is what scrollLeft counts in.
    const at = headAt(f, el.frames, rows.clientWidth, rows.offsetLeft, scroll.offsetLeft, scroll.clientLeft);
    if ((player.playing && catchUp) || ((player.playing || back) && leftView(scroll.scrollLeft, scroll.clientWidth, lastX, at))) {
      const to = follow(scroll.scrollLeft, scroll.clientWidth, at);
      if (to !== scroll.scrollLeft) { scroll.scrollLeft = to; ui.scrollX = to; }
    }
    if (player.playing) catchUp = false;
    lastX = at;
  };
  const defs = h("div", { "aria-hidden": "true", style: { position: "absolute", width: 0, height: 0, overflow: "hidden" } });
  defs.innerHTML = `<svg width="0" height="0">${Object.entries(lines).map(([sid, e]) => `<filter id="ads-match-${sid}" color-interpolation-filters="sRGB"><feComponentTransfer>` +
    ["R", "G", "B"].map((ch, i) => `<feFunc${ch} type="linear" slope="${e.a[i]}" intercept="${e.b[i] / 255}"/>`).join("") + "</feComponentTransfer></filter>").join("")}</svg>`;
  const grade = grading(p,lines,toast);
  const player = (ui.player = makePlayer(ctx, el, onTime, lines, grade));
  ui.keys = { " ": () => player.toggle(), arrowleft: () => player.seek(ui.at - 1), arrowright: () => player.seek(ui.at + 1) };

  // A film that is not 9:16 is shown in its own shape, so a still is seen as the export crops it. A 9:16 film is left
  // exactly as the page has always drawn it.
  const mixButton = mode==="clips" && c.lanes.length ? btn("Preview mix", { quiet:true, onclick:async()=>{
    const active = !!player.mix.src;
    player.pause();
    mixButton.disabled = true;
    try {
      if (active) { player.mix.removeAttribute("src"); player.mix.load(); }
      else {
        mixButton.textContent = "Mixing…";
        const r = await post("/ads/api/sound/mix",stamp);
        if (!mixButton.isConnected) return;
        player.mix.src = media(r.mix.file);
      }
      player.vids.forEach(v=>{v.muted=!active;});
      mixButton.textContent = active ? "Preview mix" : "Mix on · use clip audio";
      if (!active) player.play();
    } catch(e) { mixButton.textContent = "Preview mix"; toast(e.message,"bad"); }
    finally { mixButton.disabled=false; }
  }}) : null;
  const shape = frameShape(p.aspect);
  const viewer = h("div", { cls: "ads-cut-viewer" }, defs, h("div", { cls: "frame" + (shape ? " is-shaped" : ""), vars: shape ? { "--cut-shape": shape.shape, "--cut-ratio": shape.ratio } : null }, player.vids, player.pic), caps,
    h("div", { cls: "transport" }, playBtn, time, mixButton, player.mix, h("span", { cls: "t-meta", style: { marginLeft: "auto" } }, "Space plays · arrows step one frame")));

  // the selected clip: its panel. Drawn again by itself when another clip is chosen; the rest of the page stays.
  const keepTop = (e) => { ui.panelTop = e.currentTarget.scrollTop; };
  const board = (k) => sec(null, btn("Open on the Board", { icon: "right", onclick: () => ctx.goTo({ kind: "clip", id: k.shot }) }));
  const stillPanel = (k, sh) => {
    const said = captions(sh);
    return h("aside", { cls: "ads-cut-panel", "aria-label": "The selected shot", onscroll: keepTop },
      sec(null, h("p", { cls: "t-card" }, sh.title || sh.action || k.shot),
        h("p", { cls: "t-meta t-mono", style: { marginTop: "2px" } }, `${k.shot} · ${k.held_from ? `the picture of ${k.held_from}` : "its still"} · no kept clip`)),
      sec("In this pass", h("p", { cls: "t-body" }, heldWord(k, seconds(k.seconds))),
        h("div", { cls: "ads-kv", style: { marginTop: "8px" } }, h("span", { cls: "t-meta" }, "Plays"), h("span", { cls: "t-mono" }, `${clock(k.start_f)} to ${clock(k.start_f + k.frames)} (${seconds(k.seconds)})`)),
        h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "A still has nothing to trim, no level and no colour match. Those come with its clip.")),
      said.length ? sec("Said in this shot", said.map((w) => h("p", { cls: "t-body", style: { marginBottom: "6px" } }, h("span", { cls: "t-meta" }, w.who + ": "), w.text))) : null,
      board(k));
  };
  const panelFor = (sid) => {
    const k = clips.find((x) => x.shot === sid), sh = p.shots[k.shot];
    if (k.still) return stillPanel(k, sh);
    const nudge = (label, edge, by) => btn(label, { disabled: !!ui.error, title: `${edge === "in" ? "Start" : "End"} ${by > 0 ? "later" : "earlier"} by ${Math.abs(by)} frame${Math.abs(by) === 1 ? "" : "s"}`,
      onclick: () => edit({ id: k.shot, [edge]: (edge === "in" ? k.in_f : k.out_f) + by }) });
    const level = h("input", { type: "number", min: -40, max: 12, step: 1, value: k.level_db, "aria-label": `Level of ${k.shot} in dB`, onchange: () => act("/ads/api/cut/level", { id: k.shot, db: Number(level.value) }) });
    const mine = el.warnings.filter((w) => w.shot === k.shot);
    const cs = col.scenes[k.scene], ck = col.clips[k.shot];
    const colourNote = String((p.scenes.find((x) => x.id === k.scene) || {}).colour_note || "").trim();
    const setColour = (body, done) => grade.dirty ? toast("Apply or revert the grade first.") : act("/ads/api/cut/colour", { scene: k.scene, ...body }, done);
    const strength = h("input", { type: "number", min: 0, max: 100, step: 10, value: Math.round(cs.strength * 100), "aria-label": `How far the clips of scene ${k.scene} move, in percent`,
      onchange: () => setColour({ strength: Math.max(0, Math.min(100, Number(strength.value))) / 100 }) });
    const colourSec = sec(`Colour match in scene ${k.scene}`,
      h("div", { cls: "ads-seg", role: "group", "aria-label": `Colour match in scene ${k.scene}` },
        [[false, "Off: every clip as made"], [true, "On: even the clips out"]].map(([v, label]) => h("button", { type: "button", "aria-pressed": String(cs.on === v), onclick: () => cs.on !== v && setColour({ on: v }, `Scene ${k.scene}: colour match ${v ? "on" : "off"}`) }, label))),
      cs.on && cs.clips.length > 1 ? h("div", { style: { display: "grid", gap: "12px", marginTop: "12px" } },
        field("Match the scene to", select(null, cs.clips.map((x) => [x, x]), cs.ref || "", (v) => setColour({ ref: v }), "The clip the scene is matched to")),
        field("How far the other clips move, %", strength)) : null,
      h("p", { cls: "t-meta", style: { marginTop: "8px" } }, colourLine(ck, cs, k.shot)),
      ck && ck.diff && !ck.is_ref ? h("p", { cls: "t-meta t-mono dimmer", style: { marginTop: "4px" } }, `red ${signed(ck.diff[0])} · green ${signed(ck.diff[1])} · blue ${signed(ck.diff[2])} of 255`) : null,
      // the scene's colour note (plan section 25, step 7b): the colour the owner wants the scene to hold, written in Story; a note, never a setting
      colourNote ? h("p", { cls: "t-body", "data-part": "colour-note", style: { marginTop: "8px" } }, `${WHY_LABEL.colour_note}: ${colourNote}`) : null);
    return h("aside", { cls: "ads-cut-panel", "aria-label": "The selected clip", onscroll: keepTop },
      h("div", {cls:"grade-tabs ads-seg", role:"group","aria-label":"Clip inspector"},
        ["Edit","Color studio","Effects"].map((label,i)=>h("button",{type:"button","aria-pressed":String((ui.inspector||0)===i),onclick:()=>{
          if (grade.dirty) return toast("Apply or revert the grade first.");
          ui.inspector=i; ui.panelTop=0; pick(sid,true);
        }},label))),
      ui.inspector===2 ? effectsPanel({k,player,edit,grade,ctx,stamp}) : ui.inspector===1 ? grade.panel(k,player,edit,colourSec) : [
      sec(null, h("p", { cls: "t-card" }, sh.title || sh.action || k.shot),
        h("p", { cls: "t-meta t-mono", style: { marginTop: "2px" } }, `${k.shot} · take ${k.take}${k.quality ? ` · ${k.quality}` : ""} · ${k.width} x ${k.height}`)),
      mine.length ? sec("To look at", h("ul", { cls: "ads-list" }, mine.map((w) => h("li", {}, icon("alert", 16), h("span", {}, w.text))))) : null,
      sec("Cinematic camera", cameraPanel(k, edit, player)),
      sec("In the film", h("div", { cls: "ads-kv" }, h("span", { cls: "t-meta" }, "Plays"), h("span", { cls: "t-mono" }, `${clock(k.start_f)} to ${clock(k.start_f + k.frames)} (${seconds(k.seconds)})`),
        h("span", { cls: "t-meta" }, "Frames"), h("span", { cls: "t-mono" }, `${k.in_f} to ${k.out_f}${k.total ? ` of ${k.total}` : ""}`),
        k.carry ? [h("span", { cls: "t-meta" }, "Carried"), h("span", {}, `The first ${k.carry} frames repeat the clip before and are cut off`)] : null)),
      sec("Trim", h("div", { cls: "ads-trim" }, h("span", { cls: "t-meta" }, "Start"), nudge("−6", "in", -6), nudge("−1", "in", -1), nudge("+1", "in", 1), nudge("+6", "in", 6),
        h("span", { cls: "t-meta" }, "End"), nudge("−6", "out", -6), nudge("−1", "out", -1), nudge("+1", "out", 1), nudge("+6", "out", 6)),
        h("p", { cls: "t-meta", style: { marginTop: "8px" } }, k.trimmed ? "Trimmed by hand, in frames." : "The planned trim: the shot's length, after any carried frames."),
        k.trimmed ? h("div", { style: { marginTop: "8px" } }, btn("Back to the planned trim", { disabled: !!ui.error, onclick: () => edit({ id: k.shot }) })) : null),
      sec("Join to the clip before", joinControl(ctx, sh)),
      colourSec,
      sec("Sound", k.audio ? field("Level, dB (0 leaves it as made)", level) : h("p", { cls: "t-body dim" }, "This clip has no sound. It plays silent.")),
      board(k)]);
  };
  let panel = panelFor(ui.sel);
  // Choosing a clip does not draw the page again: the mark moves on the timeline, the panel alone is replaced and the
  // player that is there goes to the clip. The two videos and the timeline, with its scroll, stay as they are.
  const pick = (sid, seekTo) => {
    if (grade.dirty) return toast("Apply or revert the preview before changing clips.");
    grade.clear();
    const k = clips.find((x) => x.shot === sid);
    if (!k) return;
    ui.sel = sid;
    Object.entries(blocks).forEach(([s, b]) => b.setAttribute("aria-pressed", String(s === sid)));
    const next = panelFor(sid);
    panel.replaceWith(next); panel = next; panel.scrollTop = ui.panelTop;
    if (seekTo) player.seek(k.start_f);
  };

  // timeline: one scale for every row
  const pct = (f) => `${(f / el.frames) * 100}%`;
  const ruler = h("div", { cls: "row ruler", "aria-hidden": "true" });
  const step = el.seconds > 120 ? 30 : el.seconds > 40 ? 10 : el.seconds > 12 ? 5 : 1;
  // a mark near the film's end hangs to the left of its line: to the right it would stick out past the timeline
  for (let s = 0; s <= el.seconds; s += step) ruler.append(h("span", { cls: "t-meta t-mono" + (s * FPS > el.frames * 0.92 ? " end" : ""), style: { left: pct(s * FPS) } }, clock(s * FPS).replace(/\.0$/, "")));
  const still = (sid) => { const st = p.shots[sid].still, v = (st.versions || []).find((x) => x.n === st.approved && x.file); return v ? v.file : null; };
  const picRow = h("div", { cls: "row pic", role: "group", "aria-label": mode === "stills" ? "Picture: the kept clips and the stills in film order" : "Picture: the kept clips in film order" }, clips.map((x, i) => {
    const f = still(x.still && x.held_from ? x.held_from : x.shot);
    const b = h("button", { type: "button", cls: "clip is-in" + (x.join !== "cut" ? " is-carried" : "") + (x.still ? " is-still" : ""), vars: { "--i": i }, style: { left: pct(x.start_f), width: pct(x.frames) }, "aria-pressed": String(x.shot === ui.sel),
      "aria-label": x.still ? `${x.shot}, ${seconds(x.seconds)}, ${stillLabel(x)}`
        : `${x.shot}, ${seconds(x.seconds)}, ${x.join === "cut" ? "starts on a cut" : "carries on from the clip before"}${x.short_f ? ", shorter than its shot" : ""}`,
      title: x.still ? `${x.shot} · ${seconds(x.seconds)} · ${x.held_from ? `the picture of ${x.held_from}, held` : "its still, held"}` : `${x.shot} · ${seconds(x.seconds)}${x.short_f ? ` · ${seconds(x.short_f / FPS)} shorter than its shot` : ""}`, onclick: () => pick(x.shot, true) },
      f ? h("img", { src: media(f, 96), alt: "", loading: "lazy", width: 96, height: 171 }) : x.video && i<12 ? thumbnail(media(x.file),x) : null, h("span", { cls: "t-meta t-mono" }, x.still ? `${x.shot} · still` : x.shot),
      x.join !== "cut" ? h("span", { cls: "carry", title: x.join === "motion_sound" ? "Carries motion and sound" : "Carries motion" }, icon(x.join === "motion_sound" ? "rights" : "right", 12)) : null);
    blocks[x.shot] = b;
    return b;
  }));
  const soundRow = h("div", { cls: "row", role: "group", "aria-label": "Clip sound" }, clips.map((x) => h("span", { cls: "snd" + (x.audio ? "" : " is-silent"), style: { left: pct(x.start_f), width: pct(x.frames) },
    title: x.still ? `${x.shot}: a still, without sound` : x.audio ? `${x.shot}: its own sound${x.level_db ? `, ${x.level_db > 0 ? "+" : ""}${x.level_db} dB` : ""}` : `${x.shot}: no sound` })));
  const file = h("input", { type: "file", accept: ".wav,.mp3,.flac,.m4a,.ogg,audio/*", hidden: true, "aria-label": "Choose a sound file for a new lane", onchange: async () => {
    const f = file.files[0]; if (!f) return;
    const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });
    await act("/ads/api/cut/lane_add", { filename: f.name, data }, `${f.name} was added as a sound lane`);
  } });
  const laneRows = c.lanes.map((l) => {
    const a = Math.min(el.frames, l.start_s * FPS), b = Math.min(el.frames, l.seconds ? a + l.seconds * FPS : el.frames);
    const start = h("input", { type: "number", min: 0, step: 0.5, value: l.start_s, "aria-label": `${l.label}: starts at, seconds`, onchange: () => act("/ads/api/cut/lane", { n: l.n, start_s: Number(start.value) }) });
    const lev = h("input", { type: "number", min: -40, max: 12, step: 1, value: l.level_db, "aria-label": `${l.label}: level in dB`, onchange: () => act("/ads/api/cut/lane", { n: l.n, level_db: Number(lev.value) }) });
    return [h("div", { cls: "lane-name" }, h("span", { cls: "t-body ellipsis", title: l.label }, l.label),
      h("label", { cls: "t-meta" }, "At ", start, " s"), h("label", { cls: "t-meta" }, lev, " dB"),
      h("label",{cls:"t-meta",title:"Silence the original clip tracks while this lane is on"},
        h("input",{type:"checkbox",checked:!!l.mute_clips,onchange:e=>act("/ads/api/cut/lane",{n:l.n,mute_clips:e.target.checked})}),"Mute clips"),
      btn(l.on ? "On" : "Off", { quiet: true, title: l.on ? "This lane is in the mix. Click to leave it out." : "This lane is left out of the mix. Click to put it back.", onclick: () => act("/ads/api/cut/lane", { n: l.n, on: !l.on }) }),
      btn("", { quiet: true, icon: "x", title: `Take ${l.label} out of the cut (its file stays in the project)`, onclick: () => act("/ads/api/cut/lane_remove", { n: l.n }, `${l.label} was taken out of the cut`) })),
    h("div", { cls: "row" }, a < el.frames ? h("span", { cls: "snd is-lane" + (l.on ? "" : " is-off"), style: { left: pct(a), width: pct(Math.max(1, b - a)) }, title: `${l.label}, from ${seconds(l.start_s)}` }) : null)];
  });
  const rows = h("div", { cls: "inner", style: { minWidth: `${Math.round(el.seconds * (ui.scale ?? 12))}px` }, onclick: (e) => {
    if (e.target.closest("button, input, label")) return;
    const r = rows.getBoundingClientRect(); player.seek(((e.clientX - r.left) / r.width) * el.frames);
  } }, ruler, picRow, soundRow, laneRows.map((x) => x[1]), head2);
  const frameTime = h("span", { cls:"t-meta t-mono", style:{color:"var(--accent)"} });
  const names = h("div", { cls: "names" }, frameTime, h("span", { cls: "t-meta" }, "Picture"), h("span", { cls: "t-meta" }, "Clip sound"), laneRows.map((x) => x[0]));
  // how far the timeline is scrolled sideways is kept as it changes, so the next drawing of the page can put it back
  // the timeline is drawn to scale, 12 px a second, so a long film is wider than the window: the one thing in the Studio
  // that is meant to scroll sideways, and it says so (Check the interface, rule 2)
  const scroll = h("div", { cls: "scroll", "data-sideways": "", onscroll: () => { ui.scrollX = scroll.scrollLeft; } }, rows);
  const timeline = h("section", { cls: "ads-timeline", "aria-label": "Timeline" }, names, scroll);

  const general = el.warnings.filter((w) => !w.shot);
  const page = h("div", { cls: "ads-page is-in ads-cut" }, head(exportBox), stale,
    h("div", { cls: "ads-cut-top" }, viewer, panel, h("div", { cls: "ads-cut-lanes" }, modeSeg,
      el.missing.length ? h("p", { cls: "t-meta", style: { margin: "0 0 8px" } }, `${mode === "stills" ? "Not in this pass (no kept clip and no still to show)" : "Not in the film yet (no kept clip)"}: ${el.missing.slice(0, 14).join(", ")}${el.missing.length > 14 ? ` and ${el.missing.length - 14} more` : ""}.`) : null,
      general.map((w) => h("p", { cls: "t-meta", style: { margin: "0 0 8px", color: "var(--warn)" } }, w.text)),
      editor({rows,scroll,ruler,blocks,soundRow,laneRows,el,c,ui,player,edit,ctx,edits}), timeline,
      h("div", { style: { display: "flex", gap: "12px", alignItems: "center", marginTop: "12px", flexWrap: "wrap" } }, file, btn("Add a sound file", { icon: "plus", onclick: () => file.click() }),
        h("span", { cls: "ads-why" }, "Music or effects of your own, mixed under the film. It is never given to an engine.")))),
    history);
  // Once the page is in the document: the timeline and the clip panel go back to where they were scrolled (a new
  // element starts at 0, and on a long film that is out of sight of the clip in hand), then the frame the playhead
  // is on is cued. The scroll is put back at once, before the page is painted, and again with the frame.
  const settle = () => {
    if (!page.isConnected) return false;
    if (scroll.scrollLeft !== ui.scrollX) scroll.scrollLeft = ui.scrollX;
    if (panel.scrollTop !== ui.panelTop) panel.scrollTop = ui.panelTop;
    return true;
  };
  queueMicrotask(settle);
  setTimeout(() => { if (settle()) player.seek(Math.min(ui.at, el.frames - 1)); }, 0);
  // A button pressed with the mouse does not keep the focus, so Space and the arrows go to the film and not to the
  // button again (a trim pressed twice). A press made with Enter or Space has detail 0: the focus stays on the button,
  // as a keyboard needs. On the way down, because a press may draw the page again inside the button's own handler.
  page.addEventListener("click", (e) => { const b = e.target && e.target.closest ? e.target.closest("button") : null; if (b && e.detail > 0) b.blur(); }, true);
  return page;
}
