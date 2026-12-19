import { h, btn } from "./ui.js";
import { rankings } from "./take_selection.js";

const prompt = t => String(t.provenance?.prompt || "");
const video = t => /\.(mp4|mov|webm|mkv|m4v)$/i.test(t.file || "");

// Highlight the changed span, keeping identical opening and closing words readable.
function wording(a, b) {
  const x = prompt(a).split(/(\s+)/), y = prompt(b).split(/(\s+)/);
  let i = 0, j = 0;
  while (i < x.length && x[i] === y[i]) i++;
  while (j < Math.min(x.length,y.length)-i && x.at(-1-j) === y.at(-1-j)) j++;
  return h("p", { cls: "dir-words" }, x.slice(0,i).join(""),
    h("mark", {}, x.slice(i,x.length-j).join("")), x.slice(x.length-j).join(""));
}

export function compareTakes(ctx, sh, initial, candidate, focus=null) {
  const takes = sh.takes.filter(t => t.file);
  if (takes.length < 2) return ctx.toast("Two take files are needed to compare.");
  const name = ctx.S.name;
  const {created,rev}=ctx.S.data.project;
  const pair = [initial || takes.find(t => t.n === sh.kept) || takes[0]];
  pair.push(candidate || takes.filter(t => t !== pair[0]).at(-1));
  ctx.S.root.querySelectorAll("video").forEach(v => v.pause());
  const body = h("div", { cls: "dir-stack" });
  let stop = () => {};
  const bg = ctx.dialog("Compare takes · " + sh.id, body, [btn("Close", { onclick: () => bg.remove() })]);
  bg.firstChild.classList.add("dir-wide");
  const observer = new MutationObserver(() => {
    if (!bg.isConnected) { stop(); observer.disconnect(); }
  });
  observer.observe(document.body, { childList: true, subtree: true });

  function draw() {
    stop();
    const aligned=focus&&pair[0]===initial&&pair[1]===candidate;
    const shift=aligned?(focus.b-focus.a)/24:0;
    const players = [];
    let playing = false, disposed = false, frame;
    const seek = h("input", { type: "range", min: 0, max: 0, step: 1/24, value: 0, disabled: true, "aria-label": "Compare at time" });
    const clock = h("output", {}, "0.00 s");
    const play = btn("Play both", { main: true, disabled: true, onclick: toggle });
    const message = h("span", { cls: "t-meta" });
    const report=h("div",{"aria-live":"polite"});
    const rejected=pair.some(t=>t.status==="rejected");
    const assess=btn("Rank with local AI",{disabled:rejected||!pair.every(video),onclick:async()=>{
      pause();
      assess.disabled=true;
      report.textContent="Checking both takes against the shot direction and approved references…";
      try{
        const result=await ctx.post("/ads/api/production/compare",{name,created,rev,id:sh.id,takes:pair.map(t=>t.n)});
        if(disposed||ctx.S.name!==name)return;
        report.replaceChildren(rankings(result.takes,result.winner,true));
      }catch(e){if(!disposed)report.textContent=e.message||String(e);}
      finally{assess.disabled=false;}
    }});
    const sound = btn("Audio A", { onclick: () => {
      players[0].muted = !players[0].muted;
      players[1].muted = !players[0].muted;
      sound.querySelector("span").textContent = players[0].muted ? "Audio B" : "Audio A";
    } });
    function pause() {
      playing = false; cancelAnimationFrame(frame);
      players.forEach(v => { v.pause(); v.playbackRate = 1; }); play.querySelector("span").textContent = "Play both";
    }
    stop = () => { disposed = true; pause(); };
    function at(t) { seek.value = t; clock.textContent = t.toFixed(2) + " s"; }
    function tick() {
      if (!playing || disposed) return;
      const [a,b] = players;
      if (a.ended || b.ended || a.currentTime >= Number(seek.max)) { pause(); at(Number(seek.max)); return; }
      const drift = a.currentTime + shift - b.currentTime;
      if (Math.abs(drift) > .16 && !b.seeking) b.currentTime = a.currentTime + shift;
      b.playbackRate = 1 + Math.max(-.08, Math.min(.08, drift * 2));
      at(a.currentTime); frame = requestAnimationFrame(tick);
    }
    async function toggle() {
      if (playing) return pause();
      if (Number(seek.value) >= Number(seek.max) - .04) at(Number(seek.min));
      players.forEach((v,i) => v.currentTime = Number(seek.value)+i*shift);
      playing = true; play.querySelector("span").textContent = "Pause";
      try {
        await Promise.all(players.map(v => v.play()));
        if (disposed || !playing) return pause();
        tick();
      } catch { if (playing) { pause(); message.textContent = "Playback failed. Check both files."; } }
    }
    function seekFrame(time) {
      pause();
      const f = Math.max(Math.round(Number(seek.min)*24), Math.min(Math.round(time * 24), Math.ceil(Number(seek.max) * 24) - 1));
      at(f / 24);
      players.forEach((v,i) => v.currentTime = f / 24 + i*shift);
    }
    seek.oninput = () => seekFrame(Number(seek.value));
    const step = n => btn(n < 0 ? "−1" : "+1", { title: n < 0 ? "Previous frame" : "Next frame", onclick: () => {
      if (!seek.disabled) seekFrame(Number(seek.value) + n / 24);
    } });
    function pane(t,i) {
      const other = pair[1-i], src = ctx.media(t.file), letter = i ? "B" : "A";
      const choice = h("select", { "aria-label": "Take " + letter, onchange: () => {
        const chosen = takes.find(v => v.n === Number(choice.value));
        if (chosen === other) pair.reverse(); else pair[i] = chosen;
        draw();
      } }, takes.map(v => h("option", { value: v.n, selected: v === t }, letter + " · Take " + v.n + (v.n === sh.kept ? " · kept" : v.status === "rejected" ? " · rejected" : ""))));
      const view = video(t) ? h("video", { src, playsinline: true, preload: "auto" }) : h("img", { src, alt: "Take " + t.n });
      if (video(t)) {
        view.muted = !!i;
        players.push(view);
        view.onloadedmetadata = () => {
          if (players.length === 2 && players.every(v => Number.isFinite(v.duration))) {
            seek.min = Math.max(0,-shift);
            seek.max = Math.min(players[0].duration,players[1].duration-shift);
            seek.disabled = play.disabled = false;
            if(aligned)seekFrame(focus.a/24);
          }
        };
        view.onerror = () => { pause(); message.textContent = "Cannot play take " + t.n + " in this browser."; };
      }
      const pv = t.provenance || {};
      return h("div", { cls: "dir-stack" }, h("div", { cls: "dir-row" }, choice,
        btn("Keep " + letter, { disabled: sh.kept === t.n, onclick: async () => {
          pause();
          try {
            await ctx.post("/ads/api/shot/take", { name, id: sh.id, n: t.n, action: "keep" });
            bg.remove(); if (ctx.S.name === name) { await ctx.reload(); ctx.toast(sh.id + " · take " + t.n + " kept"); }
          } catch (e) { message.textContent = e.message; }
        } })), view, h("p", { cls: "t-meta" }, [pv.engine, pv.quality, t.seed != null && "Seed " + t.seed,
          t.width && t.width + " × " + t.height, t.frames && t.frames + " frames"].filter(Boolean).join(" · ")));
    }
    const panes = pair.map(pane);
    const same = prompt(pair[0]) === prompt(pair[1]);
    body.replaceChildren(h("div", { cls: "dir-pair" }, panes),
      h("div", { cls: "dir-row" }, players.length === 2 ? [play, step(-1), seek, step(1), clock, sound,
        aligned?btn("Return to finding",{onclick:()=>seekFrame(focus.a/24)}):null] : null, message),
      h("div",{cls:"dir-row"},assess,h("small",{},rejected?"Choose two non-rejected takes to rank.":"Read-only comparison · Your kept take stays selected.")),report,
      h("strong", {}, same ? prompt(pair[0]) ? "Same prompt" : "No recorded prompts" : "Prompt changes"),
      same ? h("p", { cls: "dir-words" }, prompt(pair[0])) :
        h("div", { cls: "dir-pair" }, pair.map((t,i) => prompt(t) ? wording(t,pair[1-i]) : h("p", {}, "No recorded prompt"))));
  }
  draw();
}
