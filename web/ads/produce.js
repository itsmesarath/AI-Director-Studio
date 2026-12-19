import {h,btn} from "./ui.js";
import {minutesWord} from "./budget_logic.js";
import {detailSummary} from "./visual_intelligence.js";
import {rankings} from "./take_selection.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const small=text=>h("small",{},text);
const strong=text=>h("strong",{},text);
const countLabel=(n,label)=>n+" "+label+(n===1?"":"s");
const resourceModes={standard:"Standard",managed:"Managed",night4:"Overnight · 4 hours",night8:"Overnight · 8 hours",night12:"Overnight · 12 hours"};
const overnight=mode=>mode.startsWith("night");
function resourceMetrics(data){
  if(!data||data.error)return small("Waiting for hardware readings");
  const gib=n=>(n/1073741824).toFixed(1);
  return box("af-memory",...[["GPU free",gib(data.vram)+" / "+gib(data.total)+" GiB"],
    ["RAM free",gib(data.ram)+" GiB"],["Disk free",gib(data.disk)+" GiB"]].map(
    ([label,value])=>box("af-copy",small(label),strong(value))));
}

function resourceSummary(state){
  return [countLabel(state.waits,"wait"),Math.round(state.wait_seconds)+" s waiting",
    countLabel(state.releases,"cache release request")].join(" · ");
}

function resourcePanel(data,mode,busy,change,stats){
  const picker=h("select",{"aria-label":"Resource management",disabled:busy,
    onchange:e=>change(e.target.value)},Object.entries(resourceModes).map(([v,label])=>
      h("option",{value:v,selected:v===mode},label)));
  const night=overnight(mode);
  return box("af-strategy",h("label",{},strong("Resource management"),picker),
    resourceMetrics(data),
    mode==="standard"?small("Use the existing render queue without extra resource checks."):
      small("Wait for the GPU and request model unloading on idle engines when memory runs low. Render quality stays the same."),
    mode!=="standard"&&data.busy?small("GPU in use. Production can wait up to 10 minutes per step."):null,
    night?small("Starts now. Keep the laptop plugged in and Studio running. Windows can turn off the screen. On battery or at the limit, the active step finishes before production pauses."):null,
    night&&data.battery?box("af-warning","Plug in before starting overnight production."):null,
    night&&stats.minutes>Number(mode.slice(5))*60?box("af-warning","Estimated rendering exceeds this window. Completed work will be saved."):null);
}
const labels={library:"Library designs",still:"Opening frames",clip:"Animation",check:"Take checks",
  export:"Assembly",scan:"Final quality check"};

export function selectionOptions(visual,adaptive,mode){
  const enabled=Boolean(visual&&adaptive);
  return {select_takes:enabled&&["adaptive","pair"].includes(mode),
          adaptive_generation:enabled&&mode==="adaptive"};
}

export function progress(rows,useDrafts,select=false,onDemand=false){
  const done=rows.filter(r=>r.state==="approved").length;
  const eligible=r=>r.candidate||(select&&r.pool?.length>1);
  const blocked=rows.filter(r=>["draft","needs_redoing"].includes(r.state)&&!(eligible(r)&&useDrafts));
  const pending=rows.filter(r=>r.state==="missing"&&!eligible(r)&&["library","still","clip"].includes(r.kind))
    .flatMap(r=>select&&!onDemand&&r.kind==="clip"?[r,r]:[r]);
  const reserve=select&&onDemand?pending.filter(r=>r.kind==="clip"):[];
  const candidates=rows.filter(eligible);
  const known=pending.filter(r=>r.minutes>0);
  return {done,blocked,pending,candidates,reserve:reserve.length,
    extraMinutes:reserve.reduce((n,r)=>n+(r.minutes||0),0),
    minutes:known.reduce((n,r)=>n+r.minutes,0),partial:known.length<pending.length};
}
export function benchmarkMetrics(b){
  const rate=s=>s.tested?s.passed+" / "+s.tested:"—";
  return [["Opening passes",rate(b.first.still)],["Take passes",rate(b.first.clip)],
    ["Auto retries",b.retries],["Review flags",b.reviews],
    ["Render time",b.renders?minutesWord(b.render_seconds/60):"—"],
    ["Median per take",b.median_seconds==null?"—":Math.round(b.median_seconds)+" s"]];
}

export function adaptiveSummary(a){
  return a?.tested?a.passed+" / "+a.tested+" passed after review · "+a.notices+
    " advisory notes · "+a.manual+" held for a decision":"";
}

function benchmarkPanel(b,expanded,change,inspect,media){
  const details=h("details",{open:expanded,ontoggle:e=>{if(e.target.isConnected)change(e.target.open);}},
    h("summary",{},"Production benchmark",h("span",{},b.ready+" / "+b.total+" ready")),
    box("af-metrics",...benchmarkMetrics(b).map(([label,value])=>box("af-copy",small(label),strong(String(value))))),
    small("First automatic decision per shot across saved passes. Manual approvals are excluded. Review flags can include intentional changes."),
    box("af-title",strong(b.verified?"Export verified":b.scan?"Review export":"Awaiting export"),
      small(b.scan?b.scan.frames+" frames · "+b.scan.findings+" open findings":b.renders+" timed renders")));
  if(b.scan?.file)details.append(h("a",{cls:"ads-btn",href:media(b.scan.file),target:"_blank",rel:"noopener"},"Play latest export"));
  const summary=adaptiveSummary(b.adaptive);
  if(b.resources)details.append(box("af-step",strong("Last managed pass"),small(resourceSummary(b.resources))));
  if(summary)details.append(box("af-step",strong("Adaptive QC"),small(summary)));
  if(b.selection?.sets)details.append(box("af-step",strong("Take selection"),small(
    b.selection.takes+" options assessed · "+b.selection.selected+" selected · "+b.selection.held+" held for review")));
  const g=b.generation;
  if(g&&(g.accept+g.hold+g.retry+g.repair))details.append(box("af-step",strong("Adaptive generation"),
    box("af-copy",small(g.accept+" passed on the first take · "+g.hold+" held without a retry"),
      small(g.retry+" fresh takes · "+g.repair+" targeted repairs · "+g.recovered+" passed on retry"))));
  for(const [quality,e] of Object.entries(b.engines||{})){
    const speed=e.frames?" · "+(e.seconds*24/e.frames).toFixed(1)+" s per second of footage":"";
    details.append(box("af-step",strong(quality==="pih3_1080"?"pi-H3 · 1080p":quality),
      small(e.takes+" renders"+speed)));
  }
  for(const s of b.shots){
    if(!s.reviews&&!s.retries)continue;
    details.append(box("af-step",strong(s.id),box("af-copy",small(
      [s.reviews+" flags",s.retries+" retries",s.kept?"Kept take "+s.kept:"No kept take"].join(" · ")),
      ...(s.signals||[]).slice(0,1).map(small)),
      btn("Inspect",{quiet:true,onclick:()=>inspect({kind:s.renders?"clip":"still",id:s.id})})));
  }
  return details;
}

export function repairEnabled(visual,adaptive,retry,repair){
  return Boolean(visual&&adaptive&&retry&&repair);
}
export function produceFilm(ctx,{director=false}={}){
  const {S}=ctx,name=S.name;
  let resourceMode="standard";
  let plan,job,ready=false,visual=false,drafts=true,retry=true,batch=false,adaptive=true,repair=false,mode="standard",captions=true,busy=false,error="",timer;
  const panel=box("af-panel"),status=h("small",{role:"status",cls:"ch-status"});
  const main=btn("Start production",{main:true});
  const close=btn("Close",{onclick:()=>dismiss()});
  const modal=ctx.dialog("Produce film",panel,[status,close,main],{stay:true});
  const here=()=>modal.isConnected&&S.name===name;
  function dismiss(){clearTimeout(timer);modal.remove();}
  const opened=new Set();
  function directorSettings(){
    visual=adaptive=retry=repair=batch=true;
    mode="adaptive";
    if(plan.resources&&!plan.resources.error&&resourceMode==="standard")resourceMode="managed";
  }
  function inspect(r){
    dismiss();
    if(r.kind==="scan"){
      S.page="director";S.directorTab="Film QC";ctx.render();
    }else if(r.kind==="export")ctx.setTab("cut");
    else ctx.goTo({kind:r.kind==="check"?"clip":r.kind,id:r.id});
  }
  function toggle(label,checked,change,disabled=false){
    return h("label",{},h("input",{type:"checkbox",checked,disabled:busy||disabled,
      onchange:e=>{change(e.target.checked);paint();}}),label);
  }
  function paint(){
    if(!here())return;
    if(!plan){
      main.hidden=!error;main.firstChild.textContent="Refresh";main.onclick=()=>load(false);
      status.textContent=error||"Checking the film and local models…";return;
    }
    const active=job?.status==="running";
    const current=job?.mode==="film"&&job.rev===plan.rev;
    const complete=current&&job.export&&job.scan;
    const rows=active||complete?job.rows:plan.rows;
    const last=new Map((current||active?job.rows:[]).map(r=>[r.kind+r.id,r]));
    const options=selectionOptions(visual,adaptive,mode);
    const stats=progress(rows,visual&&drafts,options.select_takes,options.adaptive_generation);
    const flagged=rows.filter(r=>last.get(r.kind+r.id)?.state==="review");
    const running=rows.find(r=>r.state==="running");
    const at=panel.scrollTop;
    const count=rows.filter(r=>r.kind==="clip").length;
    const estimate=stats.minutes>0?minutesWord(stats.minutes)+(stats.partial?" for estimated renders":" of rendering"):"";
    const top=box("af-top",box("af-title",strong(S.data.project.title||name),
      small(active?"Running":complete?(job.status==="done"?"Exported":"Export needs review"):count+" shots")),
      h("progress",{max:rows.length||1,value:stats.done,"aria-label":"Film production progress"}),
      small(active?(running?running.id+" · "+(running.phase||running.title)+(running.percent!=null?" · "+running.percent+"%":""):"Preparing the queue…"):
        complete?job.scan.frames+" frames checked · "+job.scan.findings+" findings":
        [countLabel(stats.pending.length,"new render"),countLabel(stats.candidates.length,"draft group"),estimate].filter(Boolean).join(" · ")));
    panel.replaceChildren(top);
    if(active&&job.resources){
      const state=job.resources;
      const deadline=state.until?new Date(state.until*1000).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"}):"";
      panel.append(box("af-strategy",strong(resourceModes[state.mode]+(deadline?" · Until "+deadline:"")),
        resourceMetrics(state.reading),small(state.waiting||resourceSummary(state)),
        state.cleanup_warning?small(state.cleanup_warning):null));
    }
    if(!active&&plan.benchmark?.passes)panel.append(benchmarkPanel(plan.benchmark,opened.has("metrics"),
      open=>open?opened.add("metrics"):opened.delete("metrics"),inspect,ctx.media));
    if(error)panel.append(box("af-warning",error));
    if(!active&&current&&job.message)panel.append(box("af-notice",job.message));
    if(!active&&!complete&&rows.length){
      const settings=box("af-settings",
        ready?box("af-strategy",box("af-title",strong("Director preset"),
          btn("Use Director settings",{icon:"aperture",disabled:busy,onclick:()=>{
            directorSettings();
            paint();
          }})),
          small("Use local AI checks, adaptive takes and targeted repairs. Continue independent shots during review. Use managed resources when available. Review settings before starting.")):null,
        plan.resources?resourcePanel(plan.resources,resourceMode,busy,v=>{resourceMode=v;paint();},stats):null,
        toggle("Local AI review"+(plan.local?.model?" · "+plan.local.model:""),visual,v=>visual=v,!ready),
        toggle("Adaptive QC · Match cuts and sound to the edit",adaptive,v=>adaptive=v),
        toggle("Retry a new still or clip once if it fails quality checks",retry,v=>retry=v),
        toggle("Continue independent shots while flagged takes wait for review",batch,v=>batch=v));
      if(adaptive&&visual&&retry)settings.append(toggle("Autonomous visual repair · Use the retry for a targeted correction",repair,v=>repair=v));
      if(adaptive&&visual){
        const choices=[["standard","Standard review"],["adaptive","Adaptive generation"],["pair","Always compare two"]];
        const picker=h("select",{"aria-label":"Intelligent take selection",disabled:busy,
          onchange:e=>{mode=e.target.value;paint();}},
          choices.map(([value,text])=>h("option",{value,selected:value===mode},text)));
        settings.append(box("af-strategy",h("label",{},strong("Intelligent take selection"),picker),
          small(options.adaptive_generation?
            (retry?"Keep a passing first take. Retry once for a measured issue or an enabled repair. Repeated failures go to review.":
              "Keep a passing first take and hold any failed check. Retries are off."):
            options.select_takes?"Render two options for each new clip, including any repair. Keep the best passing take.":
              "Review each clip individually using the retry settings above.")));
        if(options.adaptive_generation&&retry&&stats.reserve)settings.append(small(
          "The estimate covers first takes. Allow up to "+countLabel(stats.reserve,"extra clip render")+
          (stats.extraMinutes&&!stats.partial?" (about "+minutesWord(stats.extraMinutes)+")":"")+" for retries."));
      }
      if(stats.candidates.length)settings.append(toggle("Review eligible drafts and approve passing versions",visual&&drafts,v=>drafts=v,!visual));
      if(options.select_takes&&drafts&&stats.candidates.length)settings.append(small("Eligible draft groups are compared without new renders."));
      if(plan.voice)settings.append(toggle("Include switchable subtitles",captions,v=>captions=v));
      panel.append(settings,small("Uses saved direction and the current timeline. New Library designs and passing renders are approved automatically. Existing approvals stay in place. Estimates exclude reviews, retries and export."));
      if(repairEnabled(visual,adaptive,retry,repair))panel.append(small("One targeted retry for new renders with supporting evidence. The Studio rechecks each repair before approval. Existing approvals and selected drafts are preserved."));
      else if(adaptive&&(!visual||mode!=="pair"))panel.append(small(visual?
        "Grounding DINO and DINOv2 measure directed details. Local AI checks the crops separately. A visual flag alone holds a take without spending a retry.":
        "Enable Local AI review to check actions, appearance and hand contact."));
      if(visual)panel.append(small("With an approved treatment, creative supervision checks new and previously approved openings before animation."));
      if(!ready)panel.append(small(plan.local?.why||"Local vision is unavailable. Technical checks remain active."));
      if(stats.blocked.length)panel.append(box("af-warning",stats.blocked.length+" items need manual review before starting."));
    }
    if(!active&&current&&job.export){
      panel.append(box("af-title",h("a",{cls:"ads-btn is-main",href:ctx.media(job.export.file),target:"_blank",rel:"noopener"},"Play film"),
        btn("Open Film QC",{onclick:()=>inspect({kind:"scan"})}),btn("Open Cut",{onclick:()=>inspect({kind:"export"})})));
    }
    for(const [kind,label] of Object.entries(labels)){
      const group=rows.filter(r=>r.kind===kind);
      if(!group.length)continue;
      const problems=group.filter(r=>stats.blocked.includes(r)||flagged.includes(r)||last.get(kind+r.id)?.state==="failed");
      const details=h("details",{open:opened.has(kind)||(!active&&problems.length>0),ontoggle:e=>{
        if(e.target.isConnected){if(e.target.open)opened.add(kind);else opened.delete(kind);}
      }},h("summary",{},label,h("span",{},problems.length?problems.length+" to review":
        group.filter(r=>r.state==="approved").length+" / "+group.length)));
      for(const r of group){
        const rec=last.get(kind+r.id);
        const info=[r.title,r.quality==="pih3_1080"?"pi-H3 · 1080p":r.quality,
          r.candidate?"Draft "+r.candidate:r.pool?.length?r.pool.length+" current drafts":"",rec?.retry?"Retried after v"+rec.retry.n:""].filter(Boolean);
        details.append(box("af-step",strong(r.id),box("af-copy",small(info.join(" · ")),
          rec?.strategy?small(rec.strategy.reason):null,
          rec?.repair?small("Visual repair · "+rec.repair.reason+(rec.repair.view?" · View "+rec.repair.view:"")+" · "+(rec.repair_status||"Pending review")):null,
          rec?.assessed?.length?rankings(rec.assessed,rec.selected):null,
          (rec?.notes||[]).map(t=>box("af-warning",t)),(rec?.advisories||[]).map(small),
          (rec?.details||[]).map(c=>h("details",{},h("summary",{},detailSummary(c)),small(c.observation),c.metrics.map(small))),
          rec?.retry?.notes?.map(t=>small("First attempt · "+t))||[],
          rec?.retry?.advisories?.map(t=>small("First attempt · "+t))||[]),
          !active&&!["export","scan"].includes(kind)?btn(problems.includes(r)?"Review":"Open",{quiet:true,onclick:()=>inspect(r)}):
          small(r.state==="approved"?"Complete":r.state)));
      }
      panel.append(details);
    }
    panel.scrollTop=at;
    const blocked=stats.blocked[0];
    status.textContent=active?"You can close this window. Keep Studio running.":complete?"Export saved locally.":
      "Technical, motion and final film checks are included.";
    main.hidden=!!complete&&!error;
    main.disabled=busy||!!(active&&job.stopping);
    main.firstChild.textContent=error?"Refresh":active?(job.stopping?"Pausing…":"Pause after step"):
      !rows.length?"Open Story":blocked?"Review "+blocked.id:current?"Resume production":"Start production";
    main.onclick=()=>{
      if(busy)return;
      if(error)return load(false);
      if(active)return act(true);
      if(!rows.length){dismiss();ctx.setTab("story");return;}
      if(blocked)return inspect(blocked);
      act(false);
    };
  }
  async function act(stop=false){
    if(busy)return;
    if(!plan)return load(false);
    busy=true;clearTimeout(timer);paint();
    try{
      const payload=stop?{name}:{name,created:plan.created,rev:plan.rev,mode:"film",confirm:"START_FILM",
        visual,retry,adaptive,resources:resourceMode,...selectionOptions(visual,adaptive,mode),repair_visual:repairEnabled(visual,adaptive,retry,repair),batch_review:batch,use_drafts:visual&&drafts,captions:!!plan.voice&&captions};
      const response=await ctx.post("/ads/api/production/"+(stop?"stop":"start"),payload);
      if(S.name!==name)return;
      job=response.job;S.data.production=job;ctx.watchRuns();
      S.root?.querySelector(".cc-home")?.updateJob?.(job);
    }catch(e){error=e.message;}
    finally{busy=false;}
    if(here()){paint();if(job?.status==="running")schedule();}
  }
  function schedule(){clearTimeout(timer);timer=setTimeout(()=>load(true),2300);}
  async function load(poll){
    if(!here()||busy)return;
    try{
      const data=await ctx.get("/ads/api/production/status?film=1&name="+encodeURIComponent(name)+(poll?"&poll=1":""));
      if(!here()||busy)return;
      error="";job=data.job;
      if(poll&&job?.status!=="running"){
        await ctx.reload();
        return load(false);
      }
      if(data.plan){
        const initial=!plan;
        plan=data.plan;
        ready=data.visual&&(!plan.local||plan.local.ready);
        if(initial){
          const previous=job?.mode==="film"?job:null;
          resourceMode=plan.resources&&!plan.resources.error&&(!previous||previous.resources)?"managed":"standard";
          repair=previous?.repair_visual??false;
          mode=previous?.adaptive_generation?"adaptive":previous?.select_takes?"pair":"standard";
          visual=!!ready&&(previous?.visual??true);drafts=previous?.use_drafts??true;
          retry=previous?.retry??true;batch=previous?.batch_review??false;adaptive=previous?.adaptive??true;captions=previous?.captions??true;
          if(director&&ready&&job?.status!=="running")directorSettings();
        }else if(!ready)visual=false;
      }
      if(job?.status==="running")schedule();
    }catch(e){error=e.message;}
    paint();
  }
  paint();load(false);
}
