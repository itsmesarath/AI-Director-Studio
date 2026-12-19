import {h,btn,icon,seconds} from "./ui.js";
import {scriptDraft,planScript,openHeld,openLook} from "./story.js";
import {directAll,makeAll} from "./auto.js";
import {editShot} from "./shot.js";
import {directFilm} from "./emotion.js";
import {checkFilm} from "./continuity_pass.js";
import {continuityReview,openReviewedShot} from "./studio.js";
import {produceFilm} from "./produce.js";
import {askDirector,conversationState} from "./conversation.js";
import {artDirection} from "./art_direction.js";
import {visualDevelopment} from "./visual_development.js";
import {openSettings} from "./settings.js";
import {modelCenter} from "./model_center.js";
import {qualityLoop} from "./quality_loop.js";
import {dotButton} from "./director_mark.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const note=text=>h("small",{},text);
const tag=text=>h("span",{cls:"cc-tag"},text);
const count=(n,label)=>n+" "+label+(n===1?"":"s");
const running=job=>job?.status==="running";
const matches=(p,r)=>r?.created===p.created&&r.rev===p.rev;

// Treat the saved export, the last production pass and the open project as
// separate facts. Approvals or edits can outlive an old job's review message.
export function nextStep(d,status){
  const p=d.project, job=running(d.production)?d.production:status?.job;
  const action=(key,title,label,detail,extra={})=>({key,title,label,detail,...extra});
  if(running(job)&&job.created===p.created){
    const row=job.rows?.find(r=>r.state==="running");
    const detail=[row?.id,job.resources?.waiting||row?.phase||row?.title,row?.percent!=null?row.percent+"%":""].filter(Boolean).join(" · ");
    return action(job.mode==="film"?"produce":"Production",job.stopping?"Pausing after this step":"Production in progress",
      "View progress",detail||"Preparing the next step.");
  }
  if(d.planning)return action("story","Planning the film","Open Story","Your plan will be ready for review here.");
  if(d.plan_waiting)return action("held","A shot plan is waiting","Review plan","Review the scenes and Library before applying the plan.");
  if(running(d.directing))return action("direct","Directing shots","View direction","Review the current pass or stop after this shot.");
  if(running(d.making)||running(d.clip_queue))return action(running(d.making)?"libraryQueue":"queue","Rendering in progress","View queue","Inspect the queue before starting another pass.");
  if(!Object.keys(p.shots).length)return action("brief","Film brief","Plan with AI","Describe the film or paste your script.");
  if(!status)return action("loading","Checking production…","","Reading this revision and the latest export.");
  if(status.error||!matches(p,status.plan))return action("refresh","Refresh production status","Refresh",status.error||"The project changed. Reload before continuing.");
  const {plan}=status, b=plan.benchmark, scan=b?.scan;
  const latest=p.cut?.exports?.at(-1);
  const currentFile=latest?.recorded_rev===p.rev&&latest?.file&&scan?.file===latest.file;
  if(currentFile&&b.verified&&scan.verified&&scan.clear&&scan.frames>0&&b.ready===b.total)
    return action("play","Export verified","Play film",scan.frames.toLocaleString()+" frames checked · "+count(scan.findings,"open finding"),{file:scan.file});
  if(currentFile)return action("Film QC","Check the export","Open Film QC","Review picture and sound before delivery.",{file:scan.file});
  if(matches(p,job)&&job.mode==="film"){
    const issue=job.rows?.find(r=>["review","failed"].includes(r.state));
    if(job.status==="review"&&issue?.kind==="scan")return action("Film QC","Review the export","Open Film QC",job.message);
    if(issue||["paused","failed","review"].includes(job.status))
      return action("produce",issue?"Review "+issue.id:"Production paused",issue?"Review production":"Resume production",
        job.message||issue?.notes?.[0]||"Review completed steps before resuming.");
  }
  const blocker=plan.rows.find(r=>r.state==="needs_redoing"||r.state==="draft"&&!r.candidate&&!r.pool?.length);
  if(blocker)return action("inspect","Review "+blocker.id,"Open "+blocker.id,
    blocker.state==="draft"?"Choose a version before continuing.":"Linked inputs changed. Check this version before rendering.",{target:blocker});
  if(d.words_waiting?.length)return action("words","Shot direction is waiting","Review "+d.words_waiting[0],
    "Check the proposed words before generating pictures.",{target:{kind:"clip",id:d.words_waiting[0]}});
  if(!p.text?.style&&!d.summary.clips.done&&!d.summary.stills.done)
    return action("look","Choose the film’s look","Choose style","Set a visual style for the shot descriptions, stills and clips.");
  if(b?.total&&b.ready===b.total)return action("produce","Ready for assembly","Review export settings","All clips are approved. Assemble the cut and check the final film.");
  return action("produce","Ready for production","Produce film","Review drafts, render settings and estimated time before starting.");
}

export function previewFrames(shots){
  const frames=shots.flatMap(sh=>{
    const v=sh.still?.versions?.find(v=>v.n===sh.still.approved&&v.file);
    return v?[{id:sh.id,title:sh.title,file:v.file}]:[];
  });
  return frames.length<=3?frames:[frames[0],frames[Math.floor(frames.length/2)],frames.at(-1)];
}

function brief(ctx){
  const {S}=ctx, d=S.data, draft=scriptDraft(S);
  const status=h("small",{role:"status"});
  const input=h("textarea",{rows:8,"aria-label":"Film brief or script",
    placeholder:"Who is the film about? What changes for them? Include the setting, length and any dialogue."},draft.text);
  const ai=btn(d.cloud?"Plan with "+d.cloud.name:d.local_model?"Plan locally":"Plan with AI",
    {icon:"script",main:true,onclick:()=>planScript(ctx,input.value)});
  const rules=btn("Plan from headings",{onclick:()=>planScript(ctx,input.value,false)});
  function update(saved){
    status.textContent=saved.temporary?"Storage unavailable. Copy your draft before closing.":d.story_blocked||
      (input.value!== (d.script||"")?"Draft saved in Story on this device.":"Review the plan before applying it.");
    ai.disabled=rules.disabled=!!d.story_blocked||!input.value.trim();
  }
  input.addEventListener("input",()=>update(scriptDraft(S,input.value)));
  update(draft);
  return box("cc-brief",h("label",{},h("strong",{},"Film brief or script"),input),status,box("cc-actions",ai,rules));
}

function gallery(ctx,shots){
  const items=previewFrames(shots);
  if(!items.length)return box("cc-script",tag("Opening sequence"),shots.slice(0,3).map(sh=>
    h("button",{type:"button",onclick:()=>ctx.goTo({kind:"clip",id:sh.id})},tag(sh.id),
      box("cc-line",h("strong",{},sh.title||sh.id),note(sh.action||sh.cuts?.[0]?.action||sh.opens||"Open the shot plan")),icon("right"))));
  return box("cc-gallery",items.map((item,i)=>h("button",{type:"button",title:item.title||item.id,
    "aria-label":"Open "+item.id+" in Studio",onclick:()=>openReviewedShot(ctx,item.id),style:{"animationDelay":i*55+"ms"}},
    h("img",{src:ctx.media(item.file,720),alt:"",onerror:e=>{e.target.hidden=true;}}),tag(item.id))));
}

export function openAgent(ctx){
  const {S}=ctx,p=S.data.project;
  const shots=p.scenes.flatMap(sc=>sc.shots.map(id=>p.shots[id])).filter(Boolean);
  const linked=checkFilm(S.data).filter(x=>x.warnings.length);
  const switchTab=tab=>{S.page="director";S.review=null;S.directorTab=tab;ctx.render();};
  const open=dest=>{
    if(dest==="look")return openLook(ctx);
    if(dest==="direct")return directAll(ctx);
    if(["library","story","cut"].includes(dest))return ctx.setTab(dest);
    switchTab(dest);
  };
  return askDirector(ctx,linked,(action,id,options)=>{
    if(action==="imageLoop"){
      const sh=p.shots[id],v=sh?.still.versions.find(x=>x.n===options.version&&x.sha256===options.sha256);
      if(!sh||(!v&&(options.version||sh.still.versions.length)))return ctx.toast("Refresh the current opening.","bad");
      return qualityLoop(ctx,sh,v,(key,n)=>openReviewedShot(ctx,key,null,n),options.strategy,options.feedback);
    }
    if(action==="panel"){
      const panel=options.panel;
      if(panel==="Camera & performance")return directFilm(ctx,id||shots[0].id);
      if(["Story","Library","Board","Cut"].includes(panel))return ctx.setTab(panel.toLowerCase());
      if(panel==="Settings")return openSettings(ctx);
      if(panel==="Model Center")return ctx.get("/ads/api/settings").then(v=>{
        if(S.data?.project?.created===p.created)modelCenter(ctx,v.local,()=>ctx.toast("Model installation complete."));
      }).catch(e=>ctx.toast(e.message,"bad"));
      if(panel==="Library batch")return makeAll(ctx);
      if(panel==="Direct every shot")return directAll(ctx);
      if(panel==="Look and places")return openLook(ctx);
      if(panel==="Studio"){S.page="studio";S.review=null;return ctx.render();}
      if(panel==="Render queue")return ctx.openQueue();
      return switchTab(panel);
    }
    if(action==="shot"||action==="stillEdit")return openReviewedShot(ctx,id,options?.idea,options?.version);
    if(action==="motion")return ctx.creativeEdit(id,options.text);
    if(action==="reviewTake"){
      S.repairReview={id,n:options.version};
      return ctx.review(id);
    }
    if(action==="references")return continuityReview(ctx);
    if(action==="creativeReview")return continuityReview(ctx,true);
    if(action==="produce")return produceFilm(ctx,options);
    const destinations={direction:"direct",repair:"Repair",quality:"Film QC",sound:"Sound Studio",cut:"cut",look:"look",story:"story"};
    if(Object.hasOwn(destinations,action))open(destinations[action]);
  });
}

export function commandCenter(ctx,switchTab,tools){
  const {S}=ctx,d=S.data,p=d.project,name=S.name;
  const shots=p.scenes.flatMap(sc=>sc.shots.map(id=>p.shots[id])).filter(Boolean);
  const linked=checkFilm(d).filter(x=>x.warnings.length);
  const home=box("ads-page cc-home"),focus=box("cc-focus"),machine=box("cc-machine");
  if(!S.root.querySelector(".cc-home"))home.classList.add("is-entering");
  const countFor=k=>d.summary[k]||{done:0,of:0};
  const guarded=()=>home.isConnected&&S.name===name&&S.data===d;
  const produce=()=>produceFilm(ctx,{director:conversationState(S).preset===true});
  const open=(dest)=>{
    if(dest==="look")return openLook(ctx);
    if(dest==="held")return openHeld(ctx);
    if(dest==="direct")return directAll(ctx);
    if(dest==="libraryQueue")return makeAll(ctx);
    if(dest==="produce")return produce();
    if(dest==="queue")return ctx.openQueue();
    if(dest==="refresh")return ctx.reload();
    if(["library","story","cut"].includes(dest))return ctx.setTab(dest);
    switchTab(dest);
  };
  const button=(label,kind,fn,extra)=>h("button",{type:"button",cls:"cc-link",onclick:fn},
    icon(kind,19),h("span",{},label),extra,icon("right",15));
  const style=p.settings?.style?.replace(/[_-]+/g," ")|| (p.text?.style?"Custom style":"Choose style");
  const link=(text,kind,to,desc)=>button(text,kind,()=>open(to),desc?note(desc):null);
  const edit=box("cc-section",tag("Creative direction"),
    link("Visual style","palette","look",style[0].toUpperCase()+style.slice(1)),
    shots.length?button("Direct every shot","pen",()=>directAll(ctx),note(d.cloud?.name||d.local_model||"Choose a model")):null,
    shots.length?button("Camera & performance","focus",()=>directFilm(ctx,shots[0].id)):null,
    shots.length?link("Sound & music","voice","Sound Studio"):[
      link("Story workspace","script","story",d.cloud?.name||d.local_model),
      box("cc-hint",note("Plan with AI for a story idea or a full script. For a screenplay with scene headings, you can also use the built-in planner.")),
      box("cc-hint",note("After you approve the plan, direct the camera, performances and sound here."))]);
  const statusLine=(k,label,kind,to)=>{
    const {done,of}=countFor(k);
    return button(label,kind,()=>open(to),box("cc-bar",
      h("progress",{max:of||1,value:done,"aria-label":label}),note(of?done+" / "+of:"Not needed")));
  };
  const stages=box("cc-section",tag("Production"),
    link("Story & shots","script","story",count(shots.length,"shot")),
    statusLine("library","Library","person","library"),statusLine("stills","Opening frames","image","Storyboard"),
    statusLine("clips","Clips","film","cut"));
  const review=box("cc-section",tag("Review & delivery"),
    button("Reference links","layers",()=>continuityReview(ctx),note(linked.length?linked.length+" to check":"Review")),
    link("Continuity repair","sliders","Repair"),link("Final quality check","shield","Film QC"),
    button("Production settings","mark",produce));
  const mast=box("cc-mast",box("cc-identity",icon("aperture",21),tag("Director  /  Command Center"),
    dotButton("Ask Director",()=>openAgent(ctx),true),
    btn(shots.length?"Visual development":"Make a film",{quiet:true,onclick:()=>visualDevelopment(ctx)}),
    shots.length?btn("Art direction",{quiet:true,onclick:()=>artDirection(ctx)}):null),
    h("details",{cls:"cc-tools"},h("summary",{},icon("grid"),"All tools",icon("down",14)),tools()));
  const title=h("h1",{},p.title||S.name);
  const duration=shots.reduce((a,s)=>a+Number(s.length_s||0),0);
  const timeLabel=h("span",{},seconds(duration)+" planned");
  const info=box("cc-meta",[...(shots.length?[count(p.scenes.length,"scene"),count(shots.length,"shot"),timeLabel]:["New film"]),
    p.aspect,p.fps+" fps"].map(t=>t===timeLabel?t:h("span",{},t)));
  function paint(status){
    const a=nextStep(d,status);
    home.dataset.action=a.key;
    timeLabel.textContent=a.key==="play"?seconds(status.plan.benchmark.scan.frames/p.fps)+" final":seconds(duration)+" planned";
    if(a.key==="brief"){
      focus.replaceChildren(brief(ctx));
      return;
    }
    const act=()=>{
      if(a.key==="inspect")return ctx.goTo(a.target);
      if(a.key==="words")return editShot(ctx,p.shots[a.target.id],{tab:"clip",at:"direct-words"});
      if(a.key==="Film QC"&&a.file)S.qcFile=a.file;
      open(a.key);
    };
    const primary=a.key==="play"?h("a",{cls:"ads-btn is-main",href:ctx.media(a.file),target:"_blank",rel:"noopener"},icon("play"),a.label):
      a.label?btn(a.label,{main:true,icon:a.key==="produce"?"film":"right",onclick:act}):null;
    const second=a.key==="held"?btn("Open Story",{onclick:()=>open("story")}):shots.length&&a.key!=="loading"?btn(a.key==="play"?"Open cut":"Storyboard",
      {icon:a.key==="play"?"cut":"grid",onclick:()=>open(a.key==="play"?"cut":"Storyboard")}):null;
    focus.replaceChildren(box("cc-next",h("strong",{},a.title),note(a.detail)),box("cc-actions",primary,second));
    const data=status?.job?.status==="running"?status.job.resources?.reading:status?.plan?.resources;
    const local=status?.plan?.local;
    machine.replaceChildren(icon("stage"),note([local?.ready?local.model:local?"Local review unavailable":null,
      data?.total?(data.vram/1073741824).toFixed(1)+" GiB GPU free":null,data?.busy?"GPU in use":null,
      status?.job?.status==="running"&&status.job.resources?.until?"Overnight pass":null].filter(Boolean).join(" · ")),
      btn("Refresh",{quiet:true,onclick:()=>ctx.reload()}));
  }
  const main=box("cc-hero",box("cc-intro",title,info,focus),shots.length?gallery(ctx,shots):edit);
  home.append(mast,main);
  if(shots.length)home.append(box("cc-desk",stages,edit,review),machine);
  let live=false;
  home.updateJob=job=>{if(guarded()&&running(job)){live=true;d.production=job;paint({job});}};
  home.updateDirection=()=>{if(guarded()&&(running(d.directing)||running(d.making)))paint(null);};
  paint(null);
  if(shots.length&&!running(d.production)){
    ctx.get("/ads/api/production/status?film=1&name="+encodeURIComponent(name)).then(r=>{
      if(!guarded()||live)return;
      if(running(r.job)&&r.job.created===p.created){d.production=r.job;ctx.watchRuns();}
      paint(r);
    }).catch(e=>{if(guarded()&&!live)paint({error:e.message||"Production status is unavailable."});});
  }
  return home;
}

