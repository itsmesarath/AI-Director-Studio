import { h, btn } from "./ui.js";
import { minutesWord } from "./budget_logic.js";
import {produceFilm} from "./produce.js";

const modes = {
  manual: ["Manual", "Open a step and make each choice yourself."],
  assisted: ["Assisted", "Make one missing image or clip, then pause for your approval. Once all clips are kept, check and export."],
  autonomous: ["Autonomous", "Approve newly generated pictures and keep new clips that pass checks. Pause on warnings or existing drafts. Export the complete cut."]
};
const labels = {library:"Library", still:"Still", clip:"Clip", check:"Review", export:"Export",scan:"Film QC"};
const meta = t => h("span",{cls:"t-meta"},t);
const row = (...kids) => h("div",{cls:"dir-row"},kids);
const key = r => r.kind + "/" + r.id;

export function productionView(ctx) {
  const {S, get, post} = ctx, name = S.name;
  const root = h("section",{cls:"dir-stack prod-panel"},meta("Reading production plan…"));
  const here = () => root.isConnected && S.name === name;
  let plan, job, memory, available, error = "", sending = false, mode = "manual", motionReview = false, visual = false, allowLight = false, captions = true;
  function open(r) {
    if (r.kind === "export") return ctx.setTab("cut");
    if (r.kind === "scan"){S.directorTab="Film QC";return ctx.render();}
    ctx.goTo({kind:r.kind === "check" ? "clip" : r.kind, id:r.id});
  }
  function paint() {
    const active = job?.status === "running", selected = active ? job.mode : mode;
    if(job?.mode==="film"&&active){
      const step=job.rows.find(r=>r.state==="running");
      root.replaceChildren(h("h2",{cls:"t-section"},"Producing film"),meta(step?step.id+" · "+(step.phase||step.title):"Running"),
        btn("View production",{main:true,onclick:()=>produceFilm(ctx)}));
      return;
    }
    const done = job?.status==="done" && job.rev===plan?.rev;
    const rows = active || done ? job.rows : plan?.rows || [];
    const finished = rows.filter(r=>r.state==="approved" || (selected==="reviewed" && r.state==="draft")).length;
    const running = rows.find(r=>r.state==="running");
    const previous = new Map((job?.rows||[]).map(r=>[key(r),r]));
    const estimates = new Map((plan?.rows||[]).map(r=>[key(r),r.minutes]));
    const missing = rows.filter(r=>["clip","library","still"].includes(r.kind) && ["running","missing"].includes(r.state));
    const known = missing.filter(r=>estimates.get(key(r))>0);
    const mins = known.reduce((n,r)=>n+Math.max(0,estimates.get(key(r))-(r.started ? (Date.now()/1000-r.started)/60 : 0)),0);
    const blocked = rows.find(r=>["draft","needs_redoing"].includes(r.state));
    const mb = bytes => (bytes/1073741824).toFixed(1);
    const choices = Object.entries(modes).map(([id,[label]])=>h("button",{type:"button",
      "aria-pressed":String(id===selected),disabled:active||sending,onclick:()=>{mode=id; paint();}},label));
    const start = () => send("start",{created:plan.created,rev:plan.rev,mode,visual,...(mode==="autonomous" && motionReview ? {motion_review:true} : {}),...(mode==="autonomous" && allowLight ? {allow_light_changes:true} : {}),...(plan.voice && captions ? {captions:true} : {}),confirm:"START_"+mode.toUpperCase()});
    const header = h("div",{cls:"dir-stack prod-summary"},
      row(h("h2",{cls:"t-section"},"Production"),meta(active ? "Running" : done ? "Complete" : "Local workflow")),
      !active?btn(job?.mode==="film"?"View film production":"Produce film",{icon:"film",onclick:()=>produceFilm(ctx)}):null,
      h("div",{cls:"prod-modes"},choices),h("p",{cls:"t-body"},modes[selected]?.[1]||"Rendering reviewed scene drafts for manual approval."),
      selected!=="manual" ? h("label",{cls:"dir-row"},h("input",{type:"checkbox",disabled:active||sending||!available,
        checked:active ? job.visual : visual,onchange:e=>{visual=e.target.checked;}}),
        "Include AI review of clips",meta("Also checks new stills even when automatic review is off. Technical checks always run.")) : null,
      selected==="autonomous" ? h("label",{cls:"dir-row"},h("input",{type:"checkbox",disabled:active||sending,
        checked:active ? job.motion_review : motionReview,onchange:e=>{motionReview=e.target.checked;}}),
        "Pause on abrupt motion",meta("Check new clips for one-frame reversals and sudden movement before keeping them.")) : null,
      selected==="autonomous" ? h("label",{cls:"dir-row"},h("input",{type:"checkbox",disabled:active||sending,
        checked:active ? job.allow_light_changes : allowLight,onchange:e=>{allowLight=e.target.checked;}}),
        "Allow lighting changes",meta("Log color and brightness shifts without pausing. Other warnings still stop the run.")) : null,
      plan?.voice && selected!=="manual" ? h("label",{cls:"dir-row"},h("input",{type:"checkbox",disabled:active||sending,
        checked:active ? job.captions : captions,onchange:e=>{captions=e.target.checked;}}),"Include switchable voiceover subtitles") : null,
      h("progress",{max:rows.length||1,value:finished,"aria-label":"Production progress"}),
      row(meta(finished+" of "+rows.length+" steps complete"),
        mins>0 ? meta("Render time left "+(known.length<missing.length?"at least ":"")+minutesWord(mins)) : null,
        memory?.vram_total ? meta(mb(memory.vram_free)+" / "+mb(memory.vram_total)+" GB GPU memory available") : null),
      running ? h("strong",{},running.id+" · "+(running.phase||running.title)+(running.percent!=null?" · "+running.percent+"%":"")) : null,
      !active && job?.message && job.rev===plan?.rev ? h("p",{cls:"dir-warn"},job.message) : null,
      done && job.export?.verification && !job.export.verification.ok ?
        h("p",{cls:"dir-warn"},job.export.verification.issues.join(" ")) : null,
      error ? row(h("p",{cls:"dir-warn"},error),btn("Refresh",{onclick:()=>load(false)})) : null,
      active ? btn(job.stopping?"Pausing after this step":"Pause after this step",{disabled:sending||job.stopping,onclick:()=>send("stop",{})}) :
      !rows.length ? btn("Open Story",{onclick:()=>ctx.setTab("story")}) :
      done ? row(h("a",{cls:"ads-btn is-main",href:ctx.media(job.export.file),target:"_blank",rel:"noopener"},"Play film"),
        btn("Open Cut",{onclick:()=>ctx.setTab("cut")})) :
      blocked ? btn("Review "+blocked.id+" · "+labels[blocked.kind],{main:true,onclick:()=>open(blocked)}) :
      selected!=="manual" ? row(btn((job?"Resume":"Start")+" "+selected+" production",{main:true,disabled:sending||!!error,onclick:start}),
        meta("Uses local models. Existing approvals and trims stay in place.")) : null);
    root.replaceChildren(header,...rows.map(r=>{
      const last = previous.get(key(r)), notes = active || job?.rev===plan?.rev ? last?.notes || [] : [];
      return h("div",{cls:"prod-step","data-state":r.state},
        h("span",{cls:"t-mono"},labels[r.kind]),
        h("div",{},h("strong",{},r.id+" · "+r.title),
          r.quality ? h("div",{},meta(r.quality==="pih3_1080"?"pi-H3 · 1080p":r.quality)) : null,
          notes.map(t=>h("p",{cls:"dir-warn"},t)),
          (active || job?.rev===plan?.rev) && last?.advisories?.length ? h("details",{},h("summary",{cls:"t-meta"},"Lighting notes · "+last.advisories.length),last.advisories.map(meta)) : null),
        meta(({approved:"Complete",missing:"Waiting",needs_redoing:"Changed",draft:"Review"})[r.state]||r.state),
        !active ? btn("Open",{quiet:true,onclick:()=>open(r)}) : null);
    }));
  }
  async function send(action,body) {
    if (sending) return;
    sending=true; error=""; paint();
    try {
      job=(await post("/ads/api/production/"+action,{name,...body})).job;
      if(S.name===name && action==="start"){ S.data.production=job; ctx.watchRuns(); }
    }
    catch(e){error=e.message;}
    sending=false;
    if(here()){ paint(); if(job?.status==="running") schedule(); }
  }
  let timer;
  function schedule(){clearTimeout(timer); timer=setTimeout(()=>load(true),2500);}
  async function load(poll) {
    if(!here()) return;
    if(sending) return schedule();
    try {
      const data=await get("/ads/api/production/status?name="+encodeURIComponent(name)+(poll?"&poll=1":""));
      if(!here()||sending) return;
      if(poll && data.job?.status!=="running") return ctx.reload();
      job=data.job; memory=data.memory; available=data.visual; error="";
      if(data.plan) plan=data.plan;
      if(job && !poll) {mode=modes[job.mode]?job.mode:"manual"; motionReview=!!job.motion_review; visual=job.visual;allowLight=!!job.allow_light_changes;captions=job.captions??true;}
      if(job?.status==="running") schedule();
    } catch(e){error=e.message;}
    if(here()) paint();
  }
  setTimeout(()=>load(false),0);
  return root;
}
