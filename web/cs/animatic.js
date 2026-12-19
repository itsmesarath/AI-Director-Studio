// Animatic player: every shot's best still held for its planned length, with the owner's temp audio
// and subtitles. Timing helpers are pure (tested with node --test); the player only reads the project
// and changes shot lengths when you drag a block edge. The MP4 is made by ffmpeg on the server on click.
import { iconEl } from "./icons.js";

export const MIN_LEN = 0.5, MAX_LEN = 60;

// A still counts only when the file is really there (the server marks missing files exists: false).
export const hasImage = (it) => !!(it && it.image && it.exists !== false);

export function timeline(items) {
  let t = 0;
  return (items || []).map((it) => { const d = Math.max(0.01, Number(it.duration) || 0); const o = { ...it, start: Math.round(t * 1000) / 1000, duration: d }; t += d; return o; });
}
export const totalOf = (tl) => (tl.length ? tl[tl.length - 1].start + tl[tl.length - 1].duration : 0);

export function itemAt(tl, t) {
  if (!tl.length) return -1;
  if (t <= 0) return 0;
  for (let i = 0; i < tl.length; i++) if (t < tl[i].start + tl[i].duration) return i;
  return tl.length - 1;
}

export function snapLen(v) {
  const n = Math.round((Number(v) || 0) * 10) / 10;
  return Math.max(MIN_LEN, Math.min(MAX_LEN, n));
}

// New length after dragging a block's right edge by dx pixels at pxPerS.
export function dragLen(len, dx, pxPerS) { return snapLen(Number(len) + dx / Math.max(1, pxPerS)); }

export function fmtClock(t) {
  t = Math.max(0, Number(t) || 0);
  const m = Math.floor(t / 60), s = t - m * 60;
  return `${m}:${s < 10 ? "0" : ""}${s.toFixed(1)}`;
}

// ---------------------------------------------------------------- player (DOM)
export function renderAnimatic(host, ctx, data) {
  const { h, S, fileSrc } = ctx;
  let tl = timeline(data.items);
  let t = 0, playing = false, raf = 0, last = 0;
  const audio = h("audio", { preload: "auto" });
  if (S.cache.animaticAudio) audio.src = fileSrc(S.cache.animaticAudio);
  const img = h("img", { cls: "csx-anim-img", alt: "" });
  const card = h("div", { cls: "csx-anim-card" });
  const sub = h("div", { cls: "csx-anim-sub", "aria-live": "polite" });
  const clock = h("span", { cls: "csx-anim-clock" }, "0:00.0");
  const stage = h("div", { cls: "csx-anim-stage", style: { aspectRatio: String(S.p.aspect || "9:16").replace(":", " / ") } }, img, card, sub);
  const bar = h("div", { cls: "csx-anim-bar", role: "slider", tabIndex: 0, "aria-label": "Animatic timeline", "aria-valuemin": 0 });
  const head = h("div", { cls: "csx-anim-head" });
  const playBtn = h("button", { cls: "csx-primary", "aria-label": "Play" }, iconEl("play"), "Play");
  let pxPerS = 40;

  const show = () => {
    const i = itemAt(tl, t); const it = tl[i];
    if (it) {
      if (hasImage(it)) { img.style.display = ""; card.style.display = "none"; const src = fileSrc(it.image, 900); if (img.dataset.src !== src) { img.src = src; img.dataset.src = src; } }
      else { img.style.display = "none"; card.style.display = ""; card.textContent = `${it.shot} · ${it.title || "no frame yet"}`; }
      sub.textContent = it.subtitle || "";
      bar.querySelectorAll(".csx-anim-block").forEach((b, k) => b.classList.toggle("csx-on", k === i));
    }
    head.style.left = t * pxPerS + "px";
    clock.textContent = `${fmtClock(t)} / ${fmtClock(totalOf(tl))}`;
    bar.setAttribute("aria-valuenow", t.toFixed(1)); bar.setAttribute("aria-valuemax", totalOf(tl).toFixed(1));
  };
  const loop = (now) => {
    if (!playing) return;
    t += (now - last) / 1000; last = now;
    if (audio.src && !audio.paused && Math.abs(audio.currentTime - t) > 0.25) t = audio.currentTime;
    if (t >= totalOf(tl)) { t = totalOf(tl); stop(); }
    show(); raf = requestAnimationFrame(loop);
  };
  const play = () => { if (t >= totalOf(tl)) t = 0; playing = true; last = performance.now(); if (audio.src) { audio.currentTime = t; audio.play().catch(() => {}); } playBtn.lastChild.textContent = "Pause"; raf = requestAnimationFrame(loop); };
  function stop() { playing = false; cancelAnimationFrame(raf); audio.pause(); playBtn.lastChild.textContent = "Play"; }
  playBtn.onclick = () => (playing ? stop() : play());

  const drawBar = () => {
    bar.innerHTML = "";
    const w = Math.max(360, (host.clientWidth || 900) - 40);
    pxPerS = Math.max(8, Math.min(120, w / Math.max(1, totalOf(tl))));
    bar.style.width = totalOf(tl) * pxPerS + "px";
    tl.forEach((it, i) => {
      const b = h("div", { cls: "csx-anim-block" + (hasImage(it) ? "" : " csx-anim-noimg"), style: { left: it.start * pxPerS + "px", width: it.duration * pxPerS + "px" }, title: `${it.shot} · ${it.duration} s${it.subtitle ? " · " + it.subtitle : ""}` },
        h("span", {}, it.shot), h("small", {}, `${it.duration.toFixed(1)} s`));
      const grip = h("div", { cls: "csx-anim-grip", title: "Drag to change this shot's length", role: "separator", "aria-label": `Length of ${it.shot}` });
      grip.addEventListener("pointerdown", (e) => {
        e.stopPropagation(); grip.setPointerCapture(e.pointerId);
        const x0 = e.clientX, len0 = it.duration;
        const mv = (ev) => { const L = dragLen(len0, ev.clientX - x0, pxPerS); b.style.width = L * pxPerS + "px"; b.querySelector("small").textContent = `${L.toFixed(1)} s`; };
        const up = (ev) => {
          grip.removeEventListener("pointermove", mv); grip.removeEventListener("pointerup", up);
          const L = dragLen(len0, ev.clientX - x0, pxPerS);
          const shot = S.p.shots.find((s) => s.id === it.shot);
          if (shot && L !== Number(shot.length_s)) { shot.length_s = L; ctx.dirty(); }
          data.items[i].duration = L; tl = timeline(data.items); drawBar(); show();
        };
        grip.addEventListener("pointermove", mv); grip.addEventListener("pointerup", up);
      });
      b.append(grip); bar.append(b);
    });
    bar.append(head);
  };
  bar.addEventListener("pointerdown", (e) => { const r = bar.getBoundingClientRect(); t = Math.max(0, Math.min(totalOf(tl), (e.clientX - r.left) / pxPerS)); if (audio.src) audio.currentTime = t; show(); });
  bar.addEventListener("keydown", (e) => {
    const i = itemAt(tl, t);
    if (e.key === "ArrowRight") { e.preventDefault(); t = tl[Math.min(tl.length - 1, i + 1)]?.start ?? t; show(); }
    if (e.key === "ArrowLeft") { e.preventDefault(); t = tl[Math.max(0, i - 1)]?.start ?? 0; show(); }
    if (e.key === " ") { e.preventDefault(); playing ? stop() : play(); }
  });
  const audioName = h("span", { cls: "csx-dim" }, S.cache.animaticAudio ? S.cache.animaticAudio.replace(/^\{(input|output)\}\//, "") : "No temp audio");
  const pickAudio = h("button", { onclick: async () => { const f = await ctx.pickFile("audio"); if (f) { S.cache.animaticAudio = f; audio.src = fileSrc(f); audioName.textContent = f.replace(/^\{(input|output)\}\//, ""); } } }, iconEl("music"), "Temp audio…");
  const clearAudio = h("button", { cls: "csx-ghost", onclick: () => { S.cache.animaticAudio = ""; audio.removeAttribute("src"); audioName.textContent = "No temp audio"; } }, "Clear");
  const counts = { frames: tl.filter(hasImage).length, cards: tl.filter((x) => !hasImage(x)).length };
  host.append(h("div", { cls: "csx-anim" },
    h("div", { cls: "csx-row" }, playBtn, clock, h("span", { cls: "csx-spacer" }), pickAudio, audioName, clearAudio),
    stage,
    h("div", { cls: "csx-anim-scroll" }, bar),
    h("div", { cls: "csx-dim" }, `${counts.frames} shots show a frame, ${counts.cards} show a title card. Drag the right edge of a block to change a shot's length (the plan updates; Undo works). Space plays and pauses; arrow keys jump between shots.`)));
  requestAnimationFrame(() => { drawBar(); show(); });
  return { stop };
}
