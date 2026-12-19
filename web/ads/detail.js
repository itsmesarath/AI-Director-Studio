import { h, btn } from "./ui.js";

const size = 48;
const note = text => h("p", { cls: "t-meta" }, text);

// Compare equal-sized patches in display RGB. Separate the mean from the
// spatial variation so a uniform exposure change doesn't imply a new pattern.
export function comparePixels(a, b) {
  if (!a.length || a.length !== b.length || a.length % 4) return null;
  const n = a.length / 4, delta = [0, 0, 0];
  let squares = 0;
  for (let i = 0; i < a.length; i += 4) {
    if (a[i+3] !== 255 || b[i+3] !== 255) return null;
    for (let c = 0; c < 3; c++) {
      const d = b[i+c] - a[i+c];
      delta[c] += d;
      squares += d*d;
    }
  }
  const mean = delta.map(v => v/n);
  const colour = Math.hypot(...mean) / Math.sqrt(3);
  const pattern = Math.sqrt(Math.max(0, squares/(3*n) - colour*colour));
  return { colour, pattern, light: .299*mean[0] + .587*mean[1] + .114*mean[2] };
}

export function detailView(ctx, title, sources, onMark) {
  const result = h("div", { cls:"dir-stack", role:"status" });
  const samples = [null, null];
  function report() {
    const diff = samples.every(Boolean) && comparePixels(...samples);
    if (!diff) {
      result.replaceChildren(note(samples.every(Boolean) ? "Choose opaque areas in both pictures." : "Select a detail in each picture to compare."));
      return;
    }
    const { colour, pattern, light } = diff;
    const advice = pattern >= 30 ? "Align the two crops first. If the design changed, check the reference sheet and describe the missing detail in the next preview." :
      colour >= 24 ? (Math.abs(light) >= .85*colour ? "Check exposure and shadows in Cut before making another take." :
      "Check the wardrobe palette and scene lighting against the approved picture.") :
      "These patches are close. Check the surrounding details and the character’s expression visually.";
    result.replaceChildren(h("strong", {}, "Colour difference " + colour.toFixed(1) + " · Pattern difference " + pattern.toFixed(1)),
      note("Lower values mean closer matches on a 0–255 scale. Lighting, framing and pose affect the result. This cannot verify identity."),
      h("p", {}, advice));
  }
  function panel({ label, media }, i) {
    const source = h("canvas", { tabindex:0, "aria-label":label + " detail position", cls:"detail-source" });
    const crop = h("canvas", { width:size, height:size, cls:"detail-crop", "aria-label":label + " sample" });
    const slider = h("input", { type:"range", min:5, max:80, value:30, "aria-label":label + " sample size", oninput:draw });
    const status = note("Loading picture…");
    let ready = false, x = .5, y = .5, chosen = false;
    function fail() {
      ready = false;
      samples[i] = null;
      status.textContent = "Could not read this picture. Check the shot media.";
      report();
    }
    function draw() {
      if (!ready) return;
      const w = source.width, h = source.height;
      const side = Math.round(Math.min(w,h)*Number(slider.value)/100);
      const left = Math.max(0, Math.min(w-side, Math.round(x*w-side/2)));
      const top = Math.max(0, Math.min(h-side, Math.round(y*h-side/2)));
      const g = source.getContext("2d"), c = crop.getContext("2d", { willReadFrequently:true });
      try {
        g.clearRect(0,0,w,h);
        g.drawImage(media,0,0,w,h);
        if (!chosen) return;
        c.clearRect(0,0,size,size);
        c.drawImage(source,left,top,side,side,0,0,size,size);
        samples[i] = c.getImageData(0,0,size,size).data;
        g.strokeStyle = "#101010";
        g.lineWidth = Math.max(4,w/110);
        g.strokeRect(left,top,side,side);
        g.strokeStyle = "#fff";
        g.lineWidth /= 2;
        g.strokeRect(left,top,side,side);
        status.textContent = slider.value + "% of short edge";
        report();
      } catch { fail(); }
    }
    function load() {
      const w = media.videoWidth || media.naturalWidth, h = media.videoHeight || media.naturalHeight;
      if (!w || !h) return fail();
      const scale = Math.min(1,1024/Math.max(w,h));
      source.width = Math.round(w*scale);
      source.height = Math.round(h*scale);
      ready = true;
      status.textContent = "Select a detail";
      draw();
    }
    source.onclick = e => {
      const rect = source.getBoundingClientRect();
      x = (e.clientX-rect.left)/rect.width;
      y = (e.clientY-rect.top)/rect.height;
      chosen = true;
      draw();
    };
    source.onkeydown = e => {
      if (!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Enter"].includes(e.key)) return;
      e.preventDefault();
      x = Math.min(1,Math.max(0,x + .01*((e.key==="ArrowRight")-(e.key==="ArrowLeft"))));
      y = Math.min(1,Math.max(0,y + .01*((e.key==="ArrowDown")-(e.key==="ArrowUp"))));
      chosen = true;
      draw();
    };
    media.addEventListener("error", fail);
    if (media.tagName === "VIDEO") {
      media.preload = "auto";
      media.addEventListener("seeked", load);
    } else {
      media.loading = "eager";
      media.addEventListener("load", load);
      if (media.complete) load();
    }
    return h("div", { cls:"dir-stack" }, h("strong", {}, label),
      h("div", { cls:"detail-stage" }, source), h("div", { cls:"dir-row" }, crop, slider, status));
  }
  const body = h("div", { cls:"dir-stack" },
    note("Click the same feature in both pictures, then adjust the sliders to match its size. Arrow keys move the selection."),
    h("div", { cls:"dir-pair detail-pair" }, sources.map(panel)), result);
  report();
  const bg = ctx.dialog(title, body, [
    btn("Close", { onclick: () => bg.remove() }),
    onMark ? btn("Mark for review", { main:true, onclick: () => { bg.remove(); onMark(); } }) : null
  ].filter(Boolean));
  bg.firstChild.classList.add("dir-wide");
}
