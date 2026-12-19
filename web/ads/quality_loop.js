import {h,btn} from "./ui.js";
import {compositionPanel,correction,repairReferences,creativePanel} from "./scene_review.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const small=text=>h("small",{},text);
const bold=text=>h("strong",{},text);
const measuredLine=r=>small(r.label+" · "+(r.unit?"":r.value.length===1?"contrast ":"RGB ")+r.value.join(" / ")+" → "+r.target.join(" / ")+(r.unit?" "+r.unit:"")+(r.within?" · within range":" · outside range"));
const resultLabel=r=>({match:"Looks consistent",unclear:"Check manually",discrepancy:"Possible mismatch",manual:"Needs review"})[r]||"Awaiting check";
// A safe starting point for manual comparison, never an approval or a recommendation.
export function refinementPreview(job,versions){
  if(job.strategy!=="refine")return;
  for(const row of [...job.history].reverse()){
    if(!row.metrics?.protected||row.checks?.guide!=="match"||row.lost?.length||row.progress==="regressed")continue;
    const version=versions.find(v=>v.n===row.n&&v.sha256===row.sha256);
    if(version)return version;
  }
}
export function allowedBudget(plan){
  if(!plan.available||!plan.refs.length)return [];
  if(plan.fix?.refine)return plan.problems.length||plan.spatial.length?[]:plan.fix.depth||plan.fix.evidence?[1]:plan.fix.adaptation?[1,2]:[1,2,3,4];
  if(plan.fix?.guide)return [1];
  if(plan.optimizer)return plan.problems.length||plan.spatial.length||plan.report&&!plan.fix?[]:[1,2,3,4];
  if(plan.fix?.category==="feedback")return plan.problems.length||plan.spatial.length?[1]:[1,2];
  if(plan.generation)return [1,2];
  if(plan.report&&!plan.fix)return [];
  if(plan.problems.length||plan.spatial.length)return [0];
  return plan.report?[1,2]:[0,1,2];
}
export function runLabel(limit,checked){
  if(!limit)return "Check locally";
  return (checked?"Create":"Check and create")+" up to "+limit+(limit===1?" draft":" drafts");
}
export const budgetLabel=n=>n===0?"Check only":n===1?"1 draft":n+" drafts";
export function referenceIssue(text,n){
  return text.replace(/ · Missing$/," · No recorded input for v"+n)
    .replace(/ · Changed$/," · Design changed since v"+n);
}

export function qualityLoop(ctx,sh,v,open,strategy=v?"smart":"generate",feedback=null){
  if(strategy==="spatial"&&v)return spatialEditor(ctx,sh,v,open,feedback);
  const optimize=strategy==="optimize";
  const refine=strategy==="refine";
  const p=ctx.S.data.project;
  const stamp={name:p.name,created:p.created,rev:p.rev,id:sh.id,n:v?.n||0,sha256:v?.sha256||"",strategy};
  if(feedback)Object.assign(stamp,{change:feedback.change,reference:feedback.reference});
  if(feedback?.guide)stamp.guide=feedback.guide;
  const query=new URLSearchParams({name:p.name,created:p.created});
  const shell=box("ql-panel"+(optimize||refine?" op-panel":""));
  const status=h("small",{role:"status"},"Reading this version…");
  const action=box("ql-action");
  const modal=ctx.dialog((refine?"Visual refinement · ":optimize?"Ideogram optimizer · ":"Image director · ")+sh.id,shell,[status,action,btn("Close",{onclick:()=>modal.remove()})]);
  let timer,plan,job,limit=0,pending=false;
  const here=()=>modal.isConnected&&ctx.S.name===p.name&&ctx.S.data.project.created===p.created;
  const picture=(file,alt,w)=>h("img",{src:ctx.media(file,w),alt,decoding:"async"});
  const source=box("ql-image",v?picture(v.file,sh.title||sh.id,960):box("ql-empty",bold("First opening frame"),small(sh.opens||sh.title||sh.id)),
    box("ql-caption",bold(sh.id+(v?"  /  v"+v.n:"")),small(sh.title||"Opening frame")));
  if(stamp.guide){
    const canvas=surface(v),placeholder=source.querySelector("img"),image=feedback.depthPreview||placeholder;
    const preview=()=>{
      if((stamp.guide.cross||stamp.guide.adaptive)&&feedback?.matchMask)matchOverlay(canvas,image,feedback.matchMask,[],stamp.guide.locks||[]);
      else if(feedback.depthPreview)canvas.getContext("2d").drawImage(image,0,0,canvas.width,canvas.height);
      else paintGuide(canvas,image,stamp.guide,[],v);
      placeholder.replaceWith(box("se-art",canvas));
    };
    if(image.naturalWidth)preview();else image.onload=preview;
    source.querySelector(".ql-caption small").textContent="Edit guide · "+(stamp.guide.mirror?"Mirrored · ":"")+(1/stamp.guide.scale).toFixed(2)+"×";
  }
  const panel=box("ql-side");
  shell.append(source,panel);
  function error(e){
    if(!here())return;
    status.textContent=e.message;
    action.replaceChildren();
    panel.replaceChildren(small(e.message),...(stamp.guide?[btn("Adjust selection",{onclick:()=>{modal.remove();spatialEditor(ctx,sh,v,open,feedback);}})]:[]),btn("Refresh review",{onclick:async()=>{
      await ctx.reload();
      if(!here())return;
      const shot=ctx.S.data.project.shots[sh.id],frame=shot?.still.versions.find(x=>x.n===v?.n);
      modal.remove();
      if(shot&&(frame||!v&&!shot.still.versions.length))qualityLoop(ctx,shot,frame,open,strategy,feedback);
    }}));
  }
  async function send(stop){
    if(pending)return;
    pending=true;
    clearTimeout(timer);
    panel.inert=action.inert=true;
    try{
      const confirm=refine?"REFINE_"+limit:stamp.guide?"SPATIAL_DRAFT":optimize?"OPTIMIZE_"+limit:feedback&&limit===2?"RECHECK_DRAFT":limit?"DRAFT":"CHECK";
      const data=await ctx.post("/ads/api/quality/"+(stop?"stop":"start"),stop?
        {name:p.name,created:p.created,token:job.token}:{...stamp,key:plan.key,limit,confirm});
      job=data.job;
      if(here())monitor();
    }catch(e){error(e);}
    finally{panel.inert=action.inert=false;pending=false;}
  }
  function history(){
    if(job.strategy==="refine")return box("ql-history",
      box("ql-line",bold("Refinement passes"),small(job.attempts+" / "+job.limit+" drafts")),
      job.history.map(row=>box("op-trial",
        box("ql-line",bold("v"+row.n+" · "+(row.label||"Source")),small(row.result==="source"?"Locked":resultLabel(row.result))),
        small(row.observation),
        ...(row.measured||[]).map(measuredLine),
        row.lost?.length?small("Review changed · "+row.lost.join(", ")):null,
        row.metrics?.region?small(row.metrics.region+" only · locked to v"+(row.anchor||job.source)):null,
        row.metrics?.tone?small("Fabric brightness · "+(row.metrics.anchor??row.metrics.base)+" → "+row.metrics.actual+" / 255 · "+
          ({light:"too light",dark:"too dark",within:"within guide range"}[row.metrics.tone])):null,
        row.metrics?.protected?small(row.metrics.locked_pixels!=null?
          row.metrics.locked_pixels.toLocaleString()+" locked pixels unchanged":"Outside pixels verified"):null,
        row.cue?h("details",{},h("summary",{},"Instruction added"),small(row.cue)):null,
        row.next?bold("Next · "+row.next):null)));
    if(job.strategy==="optimize")return box("ql-history",
      box("ql-line",bold("Prompt tests"),small(job.attempts+" / "+job.limit+" drafts")),
      job.history.map(row=>box("op-trial",
        box("ql-line",bold("v"+row.n+" · "+(row.tested?.label||(job.source?"Original":"Baseline"))),
          small(row.improved?"Improved":resultLabel(row.result))),
        box("op-tags",Object.entries(row.checks).filter(([k])=>k!=="overall").map(([k,r])=>
          h("span",{cls:r,title:k+" · "+r},k.replace("creative_","").split("/").at(-1)+" · "+(r==="discrepancy"?"issue":r)))),
        small(row.observation),
        row.lost?.length?small("Lost confirmation · "+row.lost.map(k=>k.split("/").at(-1)).join(", ")):null,
        row.tested?h("details",{},h("summary",{},"Prompt change from v"+row.parent),small(row.tested.text),
          small("Seed "+row.seed+" · "+(row.learned?"Recorded · "+row.learned:row.controlled?"Same inputs":"Comparison only · baseline differs"))):null)));
    return box("ql-history",box("ql-line",bold("Review history"),small(job.attempts+" / "+job.limit+" drafts")),
      job.history.map(row=>box("ql-row",bold("v"+row.n),box("",bold(row.result==="reported"?"Your correction":resultLabel(row.result)),small(row.observation),
        row.run?small(row.fix?.method==="generate"?"Rebuilt from references":"Targeted edit"):null))));
  }
  function compare(versions,best,preview){
    const slides=job.history.map(r=>versions.find(x=>x.n===r.n&&x.sha256===r.sha256)).filter(Boolean);
    if(!slides.length)return;
    const controls=box("op-switch");
    const show=x=>{
      source.replaceChildren(picture(x.file,"Version "+x.n,1200),
        box("ql-caption",box("ql-line",bold(sh.id+"  /  v"+x.n),small(x===best?"Director’s pick":x===slides[0]?"Source":"Draft")),controls,
          savedFrame(x)&&x.status!=="rejected"?btn("Edit a saved region",{onclick:()=>{
            modal.remove();spatialEditor(ctx,ctx.S.data.project.shots[sh.id],x,open,{refine:true});
          }}):null));
      controls.replaceChildren(...slides.map(img=>h("button",{type:"button","aria-pressed":String(x===img),
        onclick:()=>show(img)},"v"+img.n)));
    };
    show(best||preview||(job.guide?slides.at(-1):slides[0]));
  }
  function active(){
    status.textContent="The loop continues if you close this window.";
    panel.replaceChildren(box("ql-line",bold(job.id+" · "+job.phase),small(job.model)),
      h("progress",{max:job.limit+(job.source?1:0),value:job.history.length,"aria-label":"Reviews completed"}),
      history(),small("Stopping prevents further edits. A check or render already underway can finish."));
    action.replaceChildren(btn(job.stopping?"Stopping…":"Stop after current step",{disabled:job.stopping,onclick:()=>send(true)}));
  }
  async function monitor(){
    if(!here())return;
    if(job.status==="running"){
      active();
      timer=setTimeout(async()=>{
        if(!here())return;
        try{
          const data=await ctx.get("/ads/api/quality/status?"+query);
          if(!data.job||data.job.token!==job.token)throw Error("The active review changed.");
          job=data.job;
          await monitor();
        }catch(e){error(e);}
      },1600);
      return;
    }
    await ctx.reload();
    if(!here())return;
    const shot=ctx.S.data.project.shots[job.id],frame=shot?.still.versions.find(x=>x.n===job.n&&x.sha256===job.sha256);
    if(frame&&job.change&&job.source!==job.n&&job.created===ctx.S.data.project.created)feedback?.completed?.(job);
    status.textContent="Approval stays with you.";
    action.replaceChildren();
    panel.replaceChildren(box("ql-line",bold(job.id+" · "+(job.status==="stopped"?"Stopped":job.status==="match"?"Looks consistent":"Review needed")),small(job.model)),
      small(job.message));
    const sameFilm=ctx.S.data.project.created===job.created;
    const rec=sameFilm&&job.rev===ctx.S.data.project.rev?job.recommendation:null;
    const versions=sameFilm?shot?.still.versions||[]:[];
    const best=versions.find(x=>x.n===rec?.n&&x.sha256===rec?.sha256);
    if(best)panel.append(box("ql-finding",bold("Director’s pick · v"+best.n),small(rec.reason)));
    if(job.held_checks?.length&&!best)panel.append(box("ql-finding",bold("Check the locked frame"),
      small("Earlier concerns about "+job.held_checks.join(" and ")+" remain open. The retry changed only the fabric.")));
    const preview=refinementPreview(job,versions);
    if(!best&&preview&&preview!==frame)panel.append(small("Showing v"+preview.n+". The latest draft still needs its guide or protected area checked."));
    if((job.strategy==="optimize"||job.guide)&&sameFilm)compare(versions,best,preview);
    if(job.guide&&sameFilm){
      const parent=versions.find(x=>x.n===job.source&&x.sha256===job.history[0]?.sha256);
      if(parent&&job.guide.adaptive)panel.append(btn("Open 3D memory",{onclick:()=>{modal.remove();sceneMemory(ctx,shot,open);}}));
      else if(parent)panel.append(btn("Refine guide on v"+parent.n,{onclick:()=>{
        modal.remove();spatialEditor(ctx,shot,parent,open,{guide:job.guide,change:job.change,reference:job.reference,refine:job.strategy==="refine"});
      }}));
    }
    panel.append(history());
    panel.scrollTop=0;
    if(!sameFilm)return;
    for(const row of job.history){
      const img=versions.find(x=>x.n===row.n&&x.sha256===row.sha256);
      if(img)panel.append(box("ql-result",picture(img.file,"Version "+row.n,360),
        btn("Open v"+row.n,{main:img===best,onclick:()=>{modal.remove();open(job.id,row.n);}})));
    }
    if(frame){
      const selected=best||preview||frame;
      action.append(btn("Open "+job.id+" · v"+selected.n,{main:true,onclick:()=>{modal.remove();open(job.id,selected.n);}}));
      if(!job.attempts&&job.history.at(-1)?.fix)panel.append(btn("Review correction",{onclick:()=>{
        modal.remove();qualityLoop(ctx,shot,frame,open);
      }}));
    }
  }
  function paint(){
    const report=plan.report;
    const choices=allowedBudget(plan);
    const list=box("ql-limits");
    const launch=btn(runLabel(limit,!!report),{main:true,onclick:()=>send(false)});
    function limits(){
      list.replaceChildren(...choices.map(n=>h("button",{type:"button","aria-pressed":String(n===limit),
        onclick:()=>{limit=n;limits();}},budgetLabel(n))));
      launch.querySelector("span").textContent=refine?"Refine · up to "+budgetLabel(limit):optimize?"Optimize · up to "+limit+(limit===1?" draft":" drafts"):feedback?(limit===2?"Make and check up to 2 drafts":"Make and check one draft"):runLabel(limit,!!report||!!plan.generation);
    }
    limit=(optimize||refine)&&choices.includes(2)?2:choices[0]||0;
    limits();
    action.replaceChildren(...(choices.length?[launch]:[]));
    status.textContent="Local review · "+plan.model;
    const refs=box("ql-refs",plan.refs.map(r=>box("ql-ref",r.detail?h("img",{alt:r.name,
      src:"/ads/api/shot/detail_preview?"+new URLSearchParams({name:p.name,id:sh.id,item:r.id,sha:r.sha}),
      onerror:e=>{if(!e.target.dataset.fallback){e.target.dataset.fallback="true";e.target.src=ctx.media(r.file,180);}}}):picture(r.file,r.name,180),
      box("",bold(r.name),small("v"+r.n+(r.detail?" · "+r.detail.replaceAll("_"," "):""))))));
    const previous=job?.id===sh.id&&job.history?.length&&(job.source===v?.n||job.history.some(x=>x.n===v?.n));
    panel.replaceChildren(...[
      refine?box("ql-controls op-intro",bold("Maximum new drafts"),list,
        plan.fix.adaptation?box("ql-finding",bold(plan.fix.name),small(plan.fix.summary),
          ...(plan.fix.adaptation.map(measuredLine)),small(plan.fix.evidence?
            "One local Ideogram draft. Only bright regions can change. The Director remeasures the edit and verifies every protected pixel.":
            "Measured → target. Only bright regions can change. A second pass runs only for a remaining measurable error.")):
        small(plan.fix.depth?(stamp.guide.cross?"3D guidance · Each foot has a separate depth range. The dimmed area stays fixed.":"3D guidance · The new crop follows the upper garment. Review the mirrored side and the rim placement."):(stamp.guide?.cross?"The earlier crop, target mask, locks and seed stay fixed across retries.":"The crop, outer boundary and seed stay fixed. For a fabric correction I can lock the rest of a draft and retry just the seam.")),
        small("Nothing is approved automatically.")):null,
      optimize?box("ql-finding op-intro",bold("Ideogram 4.6 Dev · Automatic"),
        small("Check the opening against your direction. Test one visible issue at a time, keeping the seed and reference images fixed. Stop when the checks pass or the budget runs out."),
        h("details",{},h("summary",{},"Camera and light"),small(plan.generation.camera),small(plan.generation.lighting))):
        plan.generation?box("ql-finding",bold("Ideogram 4.6 · Fresh render"),small(plan.generation.camera),small(plan.generation.lighting)):null,
      optimize&&choices.length?box("ql-controls",bold("Maximum new drafts"),list,
        small(v?"The current check costs no drafts. Only confirmed issues trigger a render.":"The first draft establishes the baseline and counts toward the limit."),
        small("Approvals and saved prompts stay unchanged.")):null,
      !optimize&&!feedback?btn("Optimize with Ideogram",{icon:"sliders",onclick:()=>{modal.remove();qualityLoop(ctx,sh,v,open,"optimize");}}):null,
      v&&!feedback&&v.status!=="rejected"?btn("Spatial edit",{icon:"focus",onclick:()=>{modal.remove();qualityLoop(ctx,sh,v,open,"spatial");}}):null,
      stamp.guide?box("ql-finding",bold("Ideogram input"),small(stamp.guide.cross?"Current v"+v.n+" + approved crop · "+plan.fix.name:"Reframed v"+v.n+(stamp.reference?" + "+plan.refs.find(r=>r.id===stamp.reference)?.name:" only"))):null,
      box("ql-line",bold(stamp.guide?"Review references":"Approved references"),small(String(plan.refs.length)+" linked")),
      plan.refs.length?refs:small("Approve a Library design to compare this frame."),
      report?box("ql-finding",bold(resultLabel(report.result)),small(report.observation),
        report.expected?small("Expected · "+report.expected):null,
        creativePanel(report),
        compositionPanel(report,r=>{
          modal.remove();
          ctx.openReview(sh.id,v.n,correction(r,repairReferences(p,sh.id,ctx.S.data.connections?.[sh.id]||[])));
        })):null,
      plan.fix?box("ql-finding",bold("Proposed change · "+plan.fix.name),small(plan.fix.change)):small(plan.reason),
      plan.fix?.restore?small(plan.fix.restore):null,
      ...plan.problems.map(text=>small(referenceIssue(text,v.n))),...plan.spatial.map(r=>small(r.observation)),
      plan.problems.length||plan.spatial.length?btn("Review references",{onclick:()=>{
        modal.remove();ctx.openReview(sh.id,v.n);
      }}):null,
      !plan.available?small("Local vision unavailable. Check Ollama in Settings."):null,
      stamp.guide?box("ql-controls",bold(plan.fix?.guide?.region_name?"Only "+plan.fix.guide.region_name.toLowerCase()+" · v"+v.n:refine?"Fixed boundary":"One spatial draft"),small(stamp.guide.cross?"Only the bright matched region can change. The earlier shot provides the second image.":stamp.guide.points.length?"Only the outlined area can change.":"Ideogram can change the full crop."),
        stamp.guide.locks?.length?small(stamp.guide.locks.length+" additional lock"+(stamp.guide.locks.length===1?"":"s")+" · amber"):null,
        stamp.guide.depth_key||stamp.guide.adaptive?btn("Back to 3D memory",{onclick:()=>{modal.remove();sceneMemory(ctx,sh,open);}}):
        btn("Adjust selection",{onclick:()=>{modal.remove();spatialEditor(ctx,sh,v,open,feedback);}})):
      optimize?null:plan.fix?.category==="feedback"?box("ql-controls",bold("Correction limit"),list,
        small(choices.length===2?"A second draft runs only if the same mistake is still visible and the other checks pass. Your original stays unchanged.":"One draft only. Review the reference or spacing warnings first.")):
      choices.length===1?small("Check only · Resolve the reference or spacing warnings before automatic edits."):
      choices.length?box("ql-controls",bold("Draft limit"),list,
        small("Each new image counts toward the limit. The Director checks each draft, edits local defects and rebuilds framing from references. You choose which version to approve.")):null,
      previous?h("details",{},h("summary",{},"Last loop · "+job.attempts+" drafts"),small(job.message),history(),
        btn("View result",{onclick:()=>monitor()})):null
    ].filter(Boolean));
  }
  async function load(){
    try{
      job=(await ctx.get("/ads/api/quality/status?"+query)).job;
      if(!here())return;
      if(job?.status==="running"){await monitor();return;}
      plan=await ctx.post("/ads/api/quality/plan",stamp);
      if(here())paint();
    }catch(e){error(e);}
  }
  load();
}

// The source and drawing surface use separate normalized coordinate spaces.
export function cropCenter(x,y,scale){
  const keep=a=>Math.min(1-scale/2,Math.max(scale/2,a));
  return {x:keep(x),y:keep(y),scale};
}
function surface(v){
  const f=1100/Math.max(v.width,v.height);
  return h("canvas",{width:Math.round(v.width*f),height:Math.round(v.height*f)});
}
function savedFrame(v){
  const s=v.provenance?.revision?.spatial_edit;
  return s?.remembered?.frame||(s?.points?.length&&s.zones?.length?s:null);
}
export function recalledGuide(v,index,text=""){
  const z=savedFrame(v)?.zones[index];
  if(!z||!Number.isInteger(index)||v.status==="rejected")return null;
  const guide={x:.5,y:.5,scale:1,mirror:false,points:structuredClone(z.points),zones:[],memory:{index,sha256:v.sha256}};
  if(z.role==="fabric"&&/\b(soften|lighter|lighten|subtle|less|fainter|reduce|paler|barely|slightly)\b/i.test(text))guide.wash=.48;
  return guide;
}
function paintGuide(canvas,image,g,line=[],v){
  const c=canvas.getContext("2d"),w=canvas.width,h=canvas.height;
  const polygon=pts=>{
    c.beginPath();
    for(const [x,y] of pts)c.lineTo(x*w,y*h);
    c.closePath();
  };
  c.save();
  if(g.mirror){c.translate(w,0);c.scale(-1,1);}
  c.drawImage(image,(g.x-g.scale/2)*image.naturalWidth,(g.y-g.scale/2)*image.naturalHeight,
    image.naturalWidth*g.scale,image.naturalHeight*g.scale,0,0,w,h);
  c.restore();
  c.save();
  if(g.points.length){polygon(g.points);c.clip();}
  const frame=g.memory?savedFrame(v):null;
  const locked=[...(g.locks||[])];
  if(frame){
    locked.push(...(v.provenance.revision.spatial_edit.remembered?.locks||[]),...(v.provenance.revision.spatial_edit.locks||[]),
      ...frame.zones.slice(g.memory.index+1).map(z=>z.points));
    polygon(frame.points);c.rect(0,0,w,h);c.fillStyle="rgba(5,9,16,.55)";c.fill("evenodd");
    polygon(frame.points);c.clip();
  }
  for(const pts of locked){polygon(pts);c.rect(0,0,w,h);c.clip("evenodd");}
  for(const z of g.zones||[]){polygon(z.points);c.fillStyle=z.color;c.fill();}
  c.restore();
  c.save();
  if(g.points.length){
    polygon(g.points);
    c.rect(0,0,w,h);
    c.fillStyle="rgba(5,9,16,.34)";
    c.fill("evenodd");
  }
  for(const pts of [g.points,line])if(pts.length){
    polygon(pts);
    c.lineWidth=4;c.strokeStyle="#65ffdc";c.stroke();
  }
  if(g.points.length){polygon(g.points);c.clip();}
  for(const pts of locked){
    polygon(pts);c.fillStyle="rgba(250,176,77,.26)";c.fill();
    c.lineWidth=4;c.strokeStyle="#ffc06c";c.stroke();
  }
  c.restore();
}

// Matching is read-only. Source geometry never defines the editable area of the target.
function matchOverlay(canvas,image,mask,links,locks=[],line=[]){
  const c=canvas.getContext("2d"),w=canvas.width,h=canvas.height;
  c.save();
  c.imageSmoothingEnabled=false;
  c.drawImage(mask,0,0,w,h);
  const overlay=c.getImageData(0,0,w,h);
  for(let i=0;i<overlay.data.length;i+=4){
    const outside=overlay.data[i]<128;
    overlay.data.set(outside?[5,9,16,155]:[77,245,206,16],i);
  }
  c.putImageData(overlay,0,0);
  c.globalCompositeOperation="destination-over";c.imageSmoothingEnabled=true;
  c.drawImage(image,0,0,w,h);c.restore();
  c.save();
  for(const [x,y] of links.filter((_,i)=>i%Math.ceil(links.length/18)===0)){
    c.beginPath();c.arc(x*w,y*h,6,0,2*Math.PI);
    c.fillStyle="#63f4d0";c.fill();c.strokeStyle="#102421";c.lineWidth=2;c.stroke();
  }
  for(const pts of [...locks,line])if(pts.length){
    c.beginPath();for(const [x,y] of pts)c.lineTo(x*w,y*h);c.closePath();
    c.fillStyle="rgba(252,180,69,.4)";c.fill();c.strokeStyle="#ffca70";c.lineWidth=4;c.stroke();
  }
  c.restore();
}

// The depth grid stores axial distance and a camera calibration, in relative units.
function depthView(frame,image){
  const {w,h,lens,range}=frame, [lo,hi]=range;
  const bytes=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0));
  const z=new DataView(bytes(frame.z).buffer),valid=bytes(frame.valid);
  const texture=document.createElement("canvas");
  texture.width=w;texture.height=h;
  const c=texture.getContext("2d");c.drawImage(image,0,0,w,h);
  const photo=c.getImageData(0,0,w,h),rgb=photo.data;
  const colors=c.createImageData(w,h),pixels=colors.data;
  const xyz=new Float32Array(3*w*h),ref=(lo+hi)/2;
  const ramp=[[13,21,49],[35,80,134],[42,172,179],[255,186,95],[255,244,197]];
  for(let i=0;i<w*h;i++){
    const d=z.getUint16(2*i,true)*frame.unit,x=i%w,y=Math.floor(i/w);
    xyz[3*i]=(x+.5-lens[0][2])*d/lens[0][0];
    xyz[3*i+1]=(y+.5-lens[1][2])*d/lens[1][1];
    xyz[3*i+2]=d;
    const t=Math.max(0,Math.min(3.999,(hi-d)/Math.max(1e-8,hi-lo)*4)),n=Math.floor(t);
    const confidence=valid[i>>3]&(128>>(i%8))?1:.52;
    const shade=.73+.27*(rgb[i*4]+rgb[i*4+1]+rgb[i*4+2])/765;
    for(let k=0;k<3;k++)pixels[4*i+k]=confidence*shade*(ramp[n][k]*(1-t+n)+ramp[n+1][k]*(t-n));
    pixels[4*i+3]=255;
  }
  c.putImageData(colors,0,0);
  const surface=document.createElement("canvas");
  surface.width=w*2;surface.height=h*2;
  const ctx=surface.getContext("2d"),buf=ctx.createImageData(w*2,h*2),ink=new Uint32Array(buf.data.buffer);
  const color=new Uint32Array(rgb.buffer),depth=new Float32Array(4*w*h);
  return (canvas,mode,yaw=0)=>{
    const out=canvas.getContext("2d");
    if(mode==="depth"){out.drawImage(texture,0,0,canvas.width,canvas.height);return;}
    const r=yaw*Math.PI/180,cs=Math.cos(r),sn=Math.sin(r);
    ink.fill(0xff17110d);depth.fill(Infinity);
    // Fit the orbit to the robust depth interval so close-ups stay in view.
    let left=0,right=0,top=0,bottom=0;
    for(const z of [lo-ref,hi-ref]){
      const d=Math.max(ref*.05,ref+z*cs-w*.5*(ref+z)/lens[0][0]*Math.abs(sn));
      const cx=lens[0][0]*z*sn/d,rx=.5*w*(ref+z)/d,ry=.5*h*(ref+z)/d;
      left=Math.min(left,cx-rx);right=Math.max(right,cx+rx);
      top=Math.min(top,-ry);bottom=Math.max(bottom,ry);
    }
    const scale=1.86*Math.min(w/(right-left),h/(bottom-top)),center=(right+left)/2;
    for(let i=0;i<w*h;i++){
      if(!(valid[i>>3]&(128>>(i%8))))continue;
      const x=xyz[3*i],z=xyz[3*i+2]-ref,d=ref+z*cs-x*sn;
      if(d<ref*.05)continue;
      const u=Math.round(w-1+scale*(lens[0][0]*(x*cs+z*sn)/d-center));
      const v=Math.round(h-1+scale*lens[1][1]*xyz[3*i+1]/d);
      if(u<=0||v<=0||u>=w*2-1||v>=h*2-1)continue;
      for(let j=-1;j<=1;j++)for(let k=-1;k<=1;k++){
        const id=(v+j)*w*2+u+k;
        if(d<depth[id]){depth[id]=d;ink[id]=color[i];}
      }
    }
    ctx.putImageData(buf,0,0);
    out.drawImage(surface,0,0,canvas.width,canvas.height);
  };
}

export async function sequenceMatch(ctx,sh,open,back,op="sequence"){
  const p=ctx.S.data.project;
  const character=op!=="sequence",fit=op==="fit";
  const data=await ctx.post("/ads/api/quality/location",{name:p.name,created:p.created,rev:p.rev,id:sh.id,op});
  const v=sh.still.versions.find(x=>x.n===data.n&&x.sha256===data.sha256);
  if(!back.isConnected)return;
  if(!v||ctx.S.name!==p.name||ctx.S.data.project.created!==p.created||ctx.S.data.project.rev!==p.rev)throw Error("The film changed. Reopen this shot.");
  const ref=data.sequence,selected=r=>!r.reason&&(!character||data.used.includes(r.id)),excluded=ref?ref.rows.filter(r=>!selected(r)):[];
  const frame=r=>h("div",{style:{display:"grid",gap:"5px",width:"70px"},title:r.title||r.name},
    h("img",{src:ctx.media(r.file,240),alt:r.title||r.name,style:{width:"70px",height:"98px",objectFit:"contain",background:"#101114",borderRadius:"6px"}}),
    r.rgb?h("span",{style:{height:"6px",borderRadius:"4px",background:"rgb("+r.rgb.join(",")+")"}}):null,
    small((r.id||(data.cast?r.name:"Library"))+" · v"+r.n));
  const status=small("");
  const panel=box("ql-panel",
    box("ql-image",h("img",{src:ctx.media(v.file,960),alt:sh.title,style:{width:"100%",maxHeight:"54vh",objectFit:"contain"}})),
    box("ql-controls",bold(data.cast?"Cast proportions":ref.design.name+" · "+ref.query),small(data.summary),
      h("div",{style:{display:"flex",gap:"10px",flexWrap:"wrap"}},...(data.cast||[ref.design,...ref.rows.filter(selected)]).map(frame)),
      excluded.length?h("details",{},h("summary",{},"Excluded views · "+excluded.length),...excluded.map(r=>h("div",{},small(r.id+" · "+(r.reason||"Region uncertain or inconsistent"))))):null,
      ...(data.checks||[]).map(r=>h("div",{style:{borderLeft:"3px solid "+(r.review?"var(--warn)":"#74b9a2"),paddingLeft:"10px"}},
        bold(r.label+(r.review?" · Review":"")),h("div",{},small(r.detail)))),
      data.before.length?bold(fit?"Visible cuff → target":"Measured color → local target"):null,...data.before.map(measuredLine),
      data.locked?h("details",{},h("summary",{},"Locked costume colors"),...data.locked.map(measuredLine)):null,
      data.review_warning?box("ql-finding",bold("Check before approval"),small(data.review_warning)):null,
      small(fit?"These are visible proportions. Check the character’s age, pose and any hidden edges by eye.":character?(data.available?"Only the measured skin regions can change. Inspect proportions before approval.":"Inspect identity and proportions before approval."):"Only material color is checked. Review anatomy, staging and earlier warnings separately.")));
  const note=ctx.dialog((fit?"Garment fit":character?"Character regions":"Sequence match")+" · "+sh.id+" · v"+v.n,panel,[status,
    !fit&&!data.available?btn(character?"Check fit":"Compare character",{onclick:async e=>{
      const b=e.currentTarget;b.disabled=true;status.textContent=character?"Measuring edges…":"Checking regions…";
      try{await sequenceMatch(ctx,sh,open,back,character?"fit":"character");note.remove();}
      catch(err){status.textContent=err.message;b.disabled=false;}
    }}):null,
    data.available?btn("Review correction",{main:true,onclick:async()=>{
      try{await depthDraft(ctx,sh,open,back,true,data);note.remove();}catch(e){status.textContent=e.message;}
    }}):btn("Inspect v"+v.n,{main:true,onclick:()=>{note.remove();back.remove();open(sh.id,v.n);}}),
    btn("Close",{onclick:()=>note.remove()})]);
}

export async function depthDraft(ctx,sh,open,back,adaptive=false,prepared=null){
  const p=ctx.S.data.project;
  const data=prepared||await ctx.post("/ads/api/quality/location",{name:p.name,created:p.created,rev:p.rev,id:sh.id,op:adaptive?"adapt":"regenerate"});
  const v=sh.still.versions.find(x=>x.n===data.n&&x.sha256===data.sha256);
  const decode=async encoded=>{
    if(!encoded)return;
    const image=new Image();image.src="data:image/png;base64,"+encoded;await image.decode();
    return image;
  };
  const [matchMask,depthPreview]=await Promise.all([decode(data.mask),decode(data.preview)]);
  if(!v||ctx.S.name!==p.name||ctx.S.data.project.created!==p.created||ctx.S.data.project.rev!==p.rev)throw Error("The film changed. Reopen this shot.");
  if(!back.isConnected)return;
  if(adaptive&&!data.available){
    const body=box("ql-controls",bold(sh.id+" · v"+v.n+" · No render queued"),small(data.summary),
      ...data.before.map(measuredLine),small("Measured → target. Check the original review warnings before approval."));
    const note=ctx.dialog(data.evidence?"Evidence-guided repair":"Adaptive 3D correction",body,[
      btn("Inspect v"+v.n,{onclick:()=>{note.remove();back.remove();open(sh.id,v.n);}}),
      btn("Close",{onclick:()=>note.remove()})]);
    return;
  }
  back.remove();
  qualityLoop(ctx,sh,v,open,"refine",{guide:data.guide,change:data.change,reference:"",refine:true,matchMask,depthPreview});
}

export function sceneMemory(ctx,sh,open,build=false){
  const p=ctx.S.data.project;
  const panel=box("ql-panel se-panel"),status=h("small",{role:"status"},"Reading approved views…");
  const modal=ctx.dialog("3D scene memory",panel,[status,btn("Close",{onclick:()=>modal.remove()})]);
  const image=async file=>{const im=new Image();im.src=ctx.media(file,1440);await im.decode();return im;};
  const xyz=a=>a.map(v=>v.toFixed(2)).join("  /  ");
  const stage=(title,canvas,caption)=>box("se-frame",box("ql-line",bold(title),small(caption)),box("se-art",canvas));
  const choice=(value,label)=>h("option",{value},label);
  const marker=(c,x,y,text,color)=>{
    c.font="600 23px system-ui";c.fillStyle=color;
    c.beginPath();c.arc(x,y,8,0,Math.PI*2);c.fill();
    c.strokeStyle="#14141b";c.lineWidth=3;c.stroke();
    const w=c.measureText(text).width+24;
    const u=Math.min(c.canvas.width-w-5,Math.max(5,x-w/2)),v=y<55?y+16:y-52;
    c.fillStyle="rgba(13,17,25,.89)";c.fillRect(u,v,w,36);
    c.fillStyle=color;c.fillText(text,u+12,v+26);
  };
  async function load(id,op="read"){
    panel.inert=true;
    status.textContent=op==="read"?"Reading approved views…":"Measuring approved views locally…";
    try{
      const data=await ctx.post("/ads/api/quality/location",{name:p.name,created:p.created,rev:p.rev,id,op});
      const {shots,location,view,detail,plate,landmarks=[]}=data;
      const shot=p.shots[id],row=shots.find(r=>r.id===id);
      const version=shot.still.versions.find(v=>v.n===row?.n);
      const [a,b]=await Promise.all([image(data.plate_file),version?image(version.file):null]);
      if(!modal.isConnected)return;
      if(ctx.S.name!==p.name||p.rev!==ctx.S.data.project.rev||p.created!==ctx.S.data.project.created)throw Error("Project changed. Reopen this view.");
      const photo=im=>surface({width:im.naturalWidth,height:im.naturalHeight});
      const left=photo(a),right=b?photo(b):null;
      const known=shots.filter(r=>r.known).length,linked=shots.filter(r=>r.aligned);
      const switcher=h("select",{"aria-label":"Location shot"},shots.map(r=>choice(r.id,r.id+" · "+r.title+(r.aligned?" · aligned":""))));
      switcher.value=id;switcher.onchange=()=>load(switcher.value);
      const mode=h("select",{"aria-label":"Scene display"},choice("image","Landmarks"),choice("depth","Relative depth"),choice("cloud","3D point clouds"));
      const yaw=h("input",{type:"range",min:-24,max:24,value:0,"aria-label":"Inspect scene angle"});
      const depthA=plate&&depthView(plate,a),depthB=b&&view?.frame&&depthView(view.frame,b);
      const draw=()=>{
        yaw.hidden=mode.value!=="cloud";
        for(const [canvas,im,render] of [[left,a,depthA],[right,b,depthB]]){
          if(!canvas)continue;
          if(render&&mode.value!=="image"){render(canvas,mode.value,+yaw.value);continue;}
          const c=canvas.getContext("2d");c.drawImage(im,0,0,canvas.width,canvas.height);
          for(const obj of (canvas===left?landmarks:view?.objects||[])){
            const [x,y,w,h]=obj.box;
            marker(c,(x+w/2)*canvas.width,(y+h/2)*canvas.height,obj.design?.name||obj.label,obj.design?"#8ef5dd":"#ffdc9b");
          }
        }
      };
      mode.onchange=yaw.oninput=draw;draw();
      const controls=box("ql-controls",bold(location.name),small(known+" / "+shots.length+" views saved · "+linked.length+" aligned"),
        shots.length?switcher:null,plate?mode:null,yaw);
      const state=view?.aligned?"Aligned to location":view?"Independent view":"Unmeasured";
      const proportions=view?.proportions;
      const notes=box("ql-finding",bold(state),
        small(view?.reason||(view?.stats?view.stats.inliers+" supported background points · "+view.stats.coverage+"/9 regions":"Build memory to check the background.")),
        view?.pose?small("Camera origin  "+xyz(view.pose.origin)):view?small("Use local depth only. Do not transfer the location camera."):null,
        proportions?small((proportions.review?"Check scale · ":"Estimated height · ")+proportions.names.join(" / ")+" · "+Math.round(proportions.measured*100)+"% vs "+Math.round(proportions.expected*100)+"% in Library"):null,
        ...(view?.uncertain||[]).map(small));
      const details=detail&&version?box("ql-controls",
        bold(detail.blocked?"Orientation conflict":"Saved match · "+detail.request.source+" → "+id),
        small(detail.geometry.summary||detail.request.query),
        ...detail.regions.map(r=>small(r.label+" · local Z "+r.xyz[2].toFixed(3))),
        shot.still.versions.some(x=>x.status==="draft"&&x.provenance?.revision?.depth_guidance&&x.provenance.revision.parent===version.n)?btn("Adaptive 3D correction",{main:true,onclick:async()=>{
          panel.inert=true;
          try{await depthDraft(ctx,shot,open,modal,true);}catch(e){status.textContent=e.message;}
          finally{panel.inert=false;}
        }}):null,
        detail.regions.length?btn("Match sequence",{onclick:async()=>{
          const prior=status.textContent;
          panel.inert=true;status.textContent="Comparing approved views…";
          try{await sequenceMatch(ctx,shot,open,modal);status.textContent=prior;}
          catch(e){status.textContent=e.message;}
          finally{panel.inert=false;}
        }}):null,
        detail.regions.length?btn("Regenerate with 3D",{main:true,onclick:async()=>{
          panel.inert=true;
          try{await depthDraft(ctx,shot,open,modal);}catch(e){status.textContent=e.message;}
          finally{panel.inert=false;}
        }}):null,
        btn(detail.blocked?"Review conflict":"Recall match",{onclick:()=>{
          modal.remove();crossCompare(ctx,shot,version,open,{cross:detail.request});
        }})):null;
      const positions=box("ql-controls",bold("Location coordinates"),small("X / Y / Z · relative units"),
        ...(view?.objects||[]).map(o=>small(o.design.name+" · "+o.association+" · "+xyz(o.location_xyz))),
        ...landmarks.map(m=>small(m.label+" · "+xyz(m.xyz))));
      const pending=!plate||known<shots.length;
      const update=btn(pending?"Build 3D memory":"Rebuild location",{main:pending,onclick:()=>load(id,pending?"build":"rebuild")});
      if(version&&!detail)controls.append(btn("Check fit",{onclick:async()=>{
        const prior=status.textContent;
        panel.inert=true;status.textContent="Checking cast proportions…";
        try{await sequenceMatch(ctx,shot,open,modal,"fit");status.textContent=prior;}
        catch(e){status.textContent=e.message;}
        finally{panel.inert=false;}
      }}));
      panel.replaceChildren(stage("Approved location",left,landmarks.length+" landmarks"),
        right?stage(id+" · v"+row.n,right,state):box("se-frame",small("Approve an opening still to add this view.")),
        box("ql-side",controls,notes,...(details?[details]:[]),update,...(plate?[positions]:[])));
      status.textContent=plate?(data.computed?"Saved locally":"From project memory")+" · "+(linked.length?"Aligned views  "+linked.map(s=>s.id).join(" · "):"No aligned views yet"):"Use approved stills to reconstruct this location.";
    }catch(e){status.textContent=e.message;}
    finally{panel.inert=false;}
  }
  load(sh.id,build?"build":"read");
}

function crossCompare(ctx,sh,v,open,previous){
  const p=ctx.S.data.project,base={name:p.name,created:p.created,rev:p.rev,id:sh.id,n:v.n,sha256:v.sha256};
  const source=h("select",{"aria-label":"Earlier approved shot"}),item=h("select",{"aria-label":"Shared Library item"});
  const query=h("input",{type:"text",maxlength:47,placeholder:"Detail, e.g. shirt or umbrella","aria-label":"Visible detail"});
  const action=h("textarea",{rows:4,maxlength:700,"aria-label":"Match instructions"});
  const before=surface(v),after=surface(v),a=small("Approved"),b=small("Target");
  const status=h("small",{role:"status"},"Choose a shared design and a visible detail.");
  const finding=small("Studio looks for the detail in both shots. Review the character and side before rendering.");
  const find=btn("Find match",{icon:"focus",onclick:()=>search(null,!!card)});
  const select=(title,labels)=>h("select",{"aria-label":title},
    Object.entries(labels).map(([value,label])=>h("option",{value},label)));
  const earlier=select("Earlier view",{"":"Earlier shot · choose view",front:"Earlier · front / toes",back:"Earlier · back / heels"});
  const target=select("Current view",{"":"Current shot · estimate view",front:"Current · front",back:"Current · back"});
  const side=select("Actor’s foot",{"":"Both feet or scripted side",left:"Actor’s left foot",right:"Actor’s right foot"});
  const views=box("ql-controls",bold("Anatomical orientation"),earlier,target,side,
    small("Choose the view of the actor. For crossed feet or a profile, use a manual selection."));
  const reframe=btn("Plan shoulder insert",{main:true,onclick:()=>{
    modal.remove();
    spatialEditor(ctx,sh,v,open,{auto:true,refine:true,change:"Reframe the "+card.match.geometry.expected+" shoulder as directed in the opening."});
  }});
  const geometry=box("ql-finding");
  const view=select("Reconstruction view",{mask:"Matching points",depth:"Relative depth",cloud:"3D point cloud"});
  const yaw=h("input",{type:"range",min:-24,max:24,value:0,"aria-label":"Orbit both views"});
  const orbit=box("ql-line",small("Orbit"),yaw,btn("Center",{onclick:()=>{yaw.value=0;draw();}}));
  const reading=small(""),depthNote=small("");
  const reconstruction=box("ql-controls",bold("Scene depth"),view,orbit,reading,depthNote);
  let views3D=[];
  view.onchange=()=>{line=[];draw();};
  yaw.oninput=()=>draw();
  const undo=btn("Undo lock",{onclick:()=>{card.guide.locks?.pop();draw();}});
  const confirm=btn("Review matched edit",{main:true,onclick:()=>{
    if(!card||line.length||!action.value.trim())return;
    modal.remove();
    qualityLoop(ctx,sh,v,open,"refine",{guide:card.guide,change:action.value.trim(),refine:true,reference:"",matchMask:dstMask});
  }});
  const stage=(title,canvas,caption)=>box("se-frame",box("ql-line",bold(title),caption),box("se-art",canvas));
  const tools=box("ql-controls",bold("Target mask"),finding,
    small("Dots show matching features. Draw amber locks on the right to preserve details. The surrounding pixels stay fixed."),undo,
    bold("Direct the edit"),action);
  const panel=box("ql-panel se-panel",stage("Earlier shot",before,a),stage(sh.id+" · v"+v.n,after,b),
    box("ql-side",box("ql-controls",bold("Cross-shot memory"),source,item,query,views,find),reconstruction,geometry,reframe,
      tools,btn("3D scene memory",{onclick:()=>{modal.remove();sceneMemory(ctx,sh,open);}}),
      btn("Manual spatial edit",{onclick:()=>{modal.remove();spatialEditor(ctx,sh,v,open,{refine:true});}})));
  const modal=ctx.dialog("Match earlier shot · "+sh.id,panel,[status,confirm,btn("Cancel",{onclick:()=>modal.remove()})]);
  let options=[],card,srcImage,dstImage,srcMask,dstMask,line=[];
  const image=async url=>{const im=new Image();im.src=url;await im.decode();return im;};
  const feet=()=>/\b(?:boots?|shoes?|sneakers?|wellies)\b/i.test(query.value);
  let preview=0;
  function reset(){
    reconstruction.hidden=true;view.value="mask";yaw.value=0;views3D=[];
    geometry.hidden=reframe.hidden=true;
    earlier.hidden=side.hidden=!feet();
    views.hidden=!feet()&&!/\b(?:shirts?|shoulders?|sleeves?|jackets?|blouses?)\b/i.test(query.value);
    target.options[0].textContent=feet()?"Current shot · choose view":"Current shot · estimate view";
    const src=options.find(x=>x.id===source.value),token=++preview;
    if(src?.file)image(ctx.media(src.file,1000)).then(im=>{
      if(token!==preview||card||!modal.isConnected)return;
      before.width=Math.round(1100*im.naturalWidth/Math.max(im.naturalWidth,im.naturalHeight));
      before.height=Math.round(1100*im.naturalHeight/Math.max(im.naturalWidth,im.naturalHeight));
      before.getContext("2d").drawImage(im,0,0,before.width,before.height);
    }).catch(()=>{});
    confirm.disabled=true;card=null;tools.hidden=true;line=[];
    for(const canvas of [before,after])canvas.getContext("2d").clearRect(0,0,canvas.width,canvas.height);
    if(dstImage)after.getContext("2d").drawImage(dstImage,0,0,after.width,after.height);
    b.textContent="Target";a.textContent="Approved";status.textContent="Choose a shared design and a visible detail.";
  }
  function populate(){
    earlier.value=target.value=side.value="";
    item.replaceChildren(...(options.find(x=>x.id===source.value)?.items||[]).map(x=>h("option",{value:x.id},x.name)));
    reset();
  }
  function draw(){
    if(!card)return;
    orbit.hidden=view.value!=="cloud";
    depthNote.textContent=view.value==="depth"?"Gold is near, blue is far. Each view has its own relative scale.":view.value==="cloud"?"Orbit to inspect visible surfaces. Gaps mark hidden or uncertain detail.":"";
    tools.hidden=!!card.blocked||view.value!=="mask";
    confirm.disabled=!!card.blocked||view.value!=="mask";
    b.textContent=view.value==="mask"?(card.blocked?"Review orientation":"Editable · "+card.match.stamp.query):"Inspect only";
    if(view.value!=="mask"&&views3D.length){
      views3D[0](before,view.value,+yaw.value);views3D[1](after,view.value,+yaw.value);
      return;
    }
    const links=card.match.links;
    matchOverlay(before,srcImage,srcMask,links);
    matchOverlay(after,dstImage,dstMask,links.map(l=>l.slice(2)),card.guide?.locks,line);
    undo.disabled=!card.guide?.locks?.length;
    const g=card.match.geometry;
    if(g?.axis){
      const c=after.getContext("2d"),x=g.axis*after.width;
      c.save();c.strokeStyle=g.blocked?"#ffbb6c":"#63f4d0";c.lineWidth=4;c.setLineDash([12,10]);
      c.beginPath();c.moveTo(x,0);c.lineTo(x,after.height*.55);c.stroke();c.restore();
    }
  }
  async function search(guide,refresh=false){
    reset();
    if(!guide&&feet()&&(!earlier.value||!target.value)){
      status.textContent="Confirm the view of both pairs first.";return;
    }
    panel.inert=true;status.textContent="Comparing both frames locally…";
    try{
      const orientation={earlier:earlier.value,target:target.value,side:side.value};
      const data=await ctx.post("/ads/api/quality/cross",{...base,...(guide?{guide}:{source:source.value,item:item.value,query:query.value.trim(),orientation,refresh})});
      if(!modal.isConnected)return;
      const s=data.match.stamp;
      if(s.sha256!==v.sha256||s.id!==sh.id||ctx.S.data.project.rev!==p.rev||ctx.S.name!==p.name)throw Error("The project changed. Reopen this shot.");
      if(guide){
        source.value=s.source;query.value=s.query;populate();item.value=s.item;
        const o=data.match.orientation;earlier.value=o.earlier;target.value=o.target;side.value=o.side;
      }
      [srcImage,srcMask,dstMask]=await Promise.all([image(ctx.media(data.source_file,1600)),image("data:image/png;base64,"+data.match.source_mask),image("data:image/png;base64,"+data.match.mask)]);
      before.width=Math.round(1100*srcImage.naturalWidth/Math.max(srcImage.naturalWidth,srcImage.naturalHeight));
      before.height=Math.round(1100*srcImage.naturalHeight/Math.max(srcImage.naturalWidth,srcImage.naturalHeight));
      a.textContent=s.source+" · v"+s.source_n;b.textContent="Editable · "+s.query;
      const g=data.match.geometry;
      geometry.hidden=!g?.summary;geometry.textContent=g?.summary||"";
      const scene=data.match.scene;
      reconstruction.hidden=false;view.hidden=!scene;depthNote.hidden=!scene;
      if(scene){
        views3D=scene.frames.map((f,i)=>depthView(f,i?dstImage:srcImage));
        reading.textContent=(data.recalled?"Recalled from 3D memory · ":data.remembered?"Saved to 3D memory · ":"")+scene.summary;
      }else reading.textContent=data.match.depth_error||"Install Depth Anything 3 Small in Model Center to compare depth.";
      if(data.blocked){
        b.textContent="Review orientation";status.textContent="Match paused · check the shoulder.";
        reframe.hidden=!g.expected;card=data;draw();return;
      }
      action.value=guide?previous.change:data.change;
      const state=Object.values(s.current||{}).join(", ");
      finding.textContent=data.match.links.length+" reciprocal matches · "+s.name+". Check the mask and left/right orientation."+(state?" Keep "+sh.id+" · "+state+".":"");
      status.textContent="The earlier crop guides appearance. This shot keeps its camera.";
      card=data;tools.hidden=false;confirm.disabled=false;draw();
    }catch(e){status.textContent=e.message;}
    finally{panel.inert=false;}
  }
  function point(e){
    const r=after.getBoundingClientRect();
    return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height].map(x=>Math.max(0,Math.min(1,+x.toFixed(5))));
  }
  after.onpointerdown=e=>{
    if(!card?.guide||view.value!=="mask"||e.button!==0||line.length)return;
    if(card.guide.locks?.length>=6){status.textContent="Six locks used. Undo to redraw.";return;}
    line=[point(e)];after.setPointerCapture(e.pointerId);
  };
  after.onpointermove=e=>{
    if(!line.length||!after.hasPointerCapture(e.pointerId))return;
    if(line.length>=256)line=line.filter((_,i)=>!(i%2));
    line.push(point(e));draw();
  };
  after.onpointerup=e=>{
    if(!line.length||!after.hasPointerCapture(e.pointerId))return;
    if(line.length>=3)(card.guide.locks??=[]).push(line);
    line=[];draw();
  };
  after.onlostpointercapture=()=>{line=[];if(card)draw();};
  source.onchange=populate;
  item.onchange=query.oninput=()=>{earlier.value=target.value=side.value="";reset();};
  earlier.onchange=target.onchange=side.onchange=reset;
  reset();panel.inert=true;
  Promise.all([ctx.post("/ads/api/quality/plan",{...base,strategy:"edit"}),image(ctx.media(v.file,1600))]).then(([plan,img])=>{
    if(!modal.isConnected)return;
    dstImage=img;options=plan.cross_sources||[];
    source.replaceChildren(...options.map(x=>h("option",{value:x.id},x.id+" · "+x.title)));
    if(previous.cross)source.value=previous.cross.source;
    populate();panel.inert=false;
    if(previous.cross){item.value=previous.cross.item;query.value=previous.cross.query;reset();}
    const saved=previous.cross?.orientation;
    if(saved){earlier.value=saved.earlier;target.value=saved.target;side.value=saved.side;}
    if(previous.guide||previous.cross)search(previous.guide);
  }).catch(e=>{status.textContent=e.message;panel.inert=false;});
}

function spatialEditor(ctx,sh,v,open,previous){
  if(previous?.cross||previous?.guide?.cross)return crossCompare(ctx,sh,v,open,previous);
  const p=ctx.S.data.project;
  const g=structuredClone(previous?.guide||{x:.5,y:.5,scale:.6,mirror:false,points:[],zones:[]});
  g.zones??=[];
  const image=new Image(),src=surface(v),out=surface(v);
  src.tabIndex=0;
  src.setAttribute("aria-label","Click or drag to position the crop");
  out.setAttribute("aria-label","Draw on the cropped opening");
  let mode="mask",line=[],drawing=false,loaded=false,planning=false;
  const undoStack=[];
  const past=sh.still.versions.slice().reverse().find(x=>{
    const r=x.provenance?.revision;
    return r?.spatial_edit&&r.parent===v.n&&r.sha256===v.sha256&&x.status!=="rejected";
  });
  const reuse=past&&!previous?.guide?btn("Reuse v"+past.n+" guide",{onclick:()=>{
    const prior=past.provenance.revision;
    if(prior.spatial_edit.cross){
      const {x,y,scale,mirror,points,zones=[],locks=[],cross}=prior.spatial_edit;
      modal.remove();
      return crossCompare(ctx,sh,v,open,{guide:{x,y,scale,mirror,points,zones,locks,cross},change:prior.quality_target?.expected||prior.change});
    }
    const r=past.provenance.revision,{x,y,scale,mirror,points,zones=[],locks=[],memory,wash}=r.spatial_edit;
    const change=r.quality_target?.expected||r.change;
    modal.remove();
    spatialEditor(ctx,sh,v,open,{guide:{x,y,scale,mirror,points,zones,locks,...(memory?{memory,wash}:{})},change,reference:r.references[0]?.key});
  }}):null;
  const message=h("small",{role:"status"},"Loading source…");
  const hint=small(""),label=bold(""),count=small("");
  const zoom=h("input",{type:"range",min:15,max:100,step:1,value:Math.round(g.scale*100),"aria-label":"Source area width"});
  const mirror=h("input",{type:"checkbox",checked:g.mirror});
  const color=h("input",{type:"color",value:"#25446d","aria-label":"Guide color"});
  const tools=box("ql-limits");
  const text=h("textarea",{rows:4,maxlength:700,"aria-label":"Edit instructions",placeholder:"Describe the change inside the outline."},
    (previous?.change||sh.opens||"").slice(0,700));
  const reference=h("select",{"aria-label":"Supporting design"},h("option",{value:""},"Use cropped source only"));
  const undo=btn("Undo",{onclick:()=>{
    const saved=undoStack.pop();
    if(!saved)return;
    resetGuide(saved.guide);select(g.memory?"lock":"mask");
    if(saved.direction){text.value=saved.direction.text;summary.textContent=saved.direction.summary;}
    zoom.value=Math.round(g.scale*100);mirror.checked=g.mirror;draw();
  }});
  function resetGuide(next){
    delete g.memory;delete g.locks;delete g.wash;
    Object.assign(g,next);
  }
  const clear=btn("Clear marks",{onclick:()=>{remember();resetGuide({points:[],zones:[]});select("mask");draw();}});
  const refine=h("input",{type:"checkbox",checked:previous?.refine});
  const review=btn("Review spatial edit",{main:true,onclick:()=>{
    if(!text.value.trim()){message.textContent="Describe the change first.";text.focus();return;}
    if(g.memory){
      const {wash}=recalledGuide(v,g.memory.index,text.value);
      if(wash===undefined)delete g.wash;else g.wash=wash;
    }
    if(refine.checked&&!g.points.length){message.textContent="Use Auto direct or outline the edit area before refining.";return;}
    if(!loaded||drawing||planning)return;
    modal.remove();
    qualityLoop(ctx,sh,v,open,refine.checked?"refine":"feedback",{change:text.value.trim(),reference:reference.value,guide:g,refine:refine.checked});
  }});
  review.disabled=true;
  const stage=(title,canvas,caption)=>box("se-frame",box("ql-line",bold(title),caption),box("se-art",canvas));
  const summary=small("Use the opening or enter a correction below. Review the guide before rendering.");
  const direct=btn("Auto direct",{icon:"focus",onclick:()=>planGuide()});
  direct.disabled=true;
  const saved=savedFrame(v);
  const across=btn("Match earlier shot",{onclick:()=>{modal.remove();crossCompare(ctx,sh,v,open,{});}});
  across.hidden=true;
  const regionButtons=saved?.zones.map((z,i)=>h("button",{type:"button",onclick:()=>{
    if(!loaded||drawing||planning)return;
    remember();
    resetGuide(recalledGuide(v,i,text.value));
    zoom.value=100;mirror.checked=false;refine.checked=true;select("lock");draw();
  }},({fabric:"Wet fabric",canopy:"Umbrella",background:"Background"})[z.role]||"Guide "+(i+1)));
  const panel=box("ql-panel se-panel",stage("Source · v"+v.n,src,label),stage("Opening",out,count),
    box("ql-side",
      across,
      btn("3D scene memory",{onclick:()=>{modal.remove();sceneMemory(ctx,sh,open);}}),
      saved?box("ql-controls",bold("Spatial memory · v"+v.n),small("Edit one saved region. The rest of this frame stays locked."),
        box("ql-limits",regionButtons)):null,
      box("ql-controls se-direct",direct,summary,h("label",{cls:"se-toggle"},refine,"Auto refine · choose draft limit next")),
      box("ql-controls",bold("01   Frame"),reuse,zoom,h("label",{cls:"se-toggle"},mirror,"Mirror horizontally"),
        small("Drag on the source to frame the detail. Mirroring reverses screen direction.")),
      box("ql-controls",bold("02   Draw on the opening"),tools,hint,
        box("ql-line",color,undo,clear)),
      box("ql-controls",bold("03   Direct the edit"),text,reference,
        small("Review before rendering · Original preserved."))));
  const modal=ctx.dialog("Spatial edit · "+sh.id,panel,[message,review,btn("Cancel",{onclick:()=>modal.remove()})]);
  function remember(direction){undoStack.push({guide:structuredClone(g),direction});if(undoStack.length>12)undoStack.shift();}
  let lastPrompt="",lastNote="";
  async function planGuide(){
    if(!loaded||drawing||planning)return;
    const typed=text.value.trim();
    const note=typed===lastPrompt?lastNote:typed===(sh.opens||"").trim()?"":typed;
    const original=summary.textContent;
    panel.inert=planning=review.disabled=true;
    summary.textContent="Locating the subject and tracing its outline…";
    message.textContent="Planning locally · No draft queued";
    try{
      const plan=await ctx.post("/ads/api/quality/spatial",{name:p.name,created:p.created,rev:p.rev,id:sh.id,n:v.n,sha256:v.sha256,note});
      if(!modal.isConnected)return;
      if(ctx.S.name!==p.name||ctx.S.data.project.rev!==p.rev||ctx.S.data.project.created!==p.created||
          plan.sha256!==v.sha256||plan.version!==v.n)throw Error("The project changed. Reopen this still.");
      remember({text:text.value,summary:original});
      resetGuide(plan.guide);
      select("mask");
      zoom.value=Math.round(g.scale*100);mirror.checked=g.mirror;
      lastNote=note;lastPrompt=text.value=plan.change;
      summary.textContent=plan.summary;
      draw();
      message.textContent=plan.model+" · "+plan.detected.join(" / ");
    }catch(e){
      summary.textContent=e.message;
      message.textContent="Guide unchanged · Manual editing available";
    }finally{
      panel.inert=planning=review.disabled=false;
    }
  }
  function draw(){
    const locked=!!(g.points.length||g.zones.length);
    zoom.disabled=mirror.disabled=locked;clear.disabled=!locked;undo.disabled=!undoStack.length;
    direct.disabled=!!(g.memory||g.locks?.length);
    src.style.cursor=locked?"default":"move";
    label.textContent=(1/g.scale).toFixed(2)+"×";
    regionButtons?.forEach((b,i)=>b.setAttribute("aria-pressed",String(g.memory?.index===i)));
    count.textContent=g.memory?"Locked outside · v"+v.n:g.points.length?"Protected outside":"Full crop";
    message.textContent=g.memory?"Original framing · only the selected region can change.":locked?"Clear marks to reframe.":g.mirror?"Mirrored crop":"Click the source to center the crop.";
    if(!image.naturalWidth)return;
    const c=src.getContext("2d"),w=src.width,h=src.height;
    const rect=[(g.x-g.scale/2)*w,(g.y-g.scale/2)*h,g.scale*w,g.scale*h];
    c.drawImage(image,0,0,w,h);
    c.beginPath();c.rect(0,0,w,h);c.rect(...rect);
    c.fillStyle="rgba(6,10,16,.58)";c.fill("evenodd");
    c.strokeStyle="#ffdfaa";c.lineWidth=4;c.strokeRect(...rect);
    paintGuide(out,image,g,line,v);
  }
  function select(kind){
    mode=kind;
    const kinds=g.memory?[["lock","Lock region"]]:[["mask","Edit boundary"],["color","Color guide"],["lock","Lock region"]];
    tools.replaceChildren(...kinds.map(([key,title])=>
      h("button",{type:"button","aria-pressed":String(key===mode),onclick:()=>select(key)},title)));
    hint.textContent=mode==="lock"?"Draw inside the outline to protect a detail. Amber areas stay unchanged.":mode==="mask"?"Outline what can change. Outside pixels stay fixed. Without an outline the entire crop can change.":
      "Draw up to six filled shapes to position objects or colors. Describe each in the instruction.";
    color.hidden=mode!=="color";
  }
  function point(e,canvas){
    const r=canvas.getBoundingClientRect();
    return [(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height].map(a=>Math.min(1,Math.max(0,+a.toFixed(5))));
  }
  function position(x,y){
    if(zoom.disabled)return;
    Object.assign(g,cropCenter(x,y,Number(zoom.value)/100));draw();
  }
  zoom.oninput=()=>position(g.x,g.y);
  mirror.onchange=()=>{g.mirror=mirror.checked;draw();};
  src.onkeydown=e=>{
    const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
    if(delta){e.preventDefault();position(g.x+.01*delta[0],g.y+.01*delta[1]);}
  };
  src.onpointerdown=e=>{if(!drawing&&e.button===0){src.setPointerCapture(e.pointerId);position(...point(e,src));}};
  src.onpointermove=e=>{if(src.hasPointerCapture(e.pointerId))position(...point(e,src));};
  out.onpointerdown=e=>{
    if(!loaded||drawing||e.button!==0)return;
    if(mode==="lock"&&(!g.points.length||g.locks?.length>=6)){
      message.textContent=g.points.length?"Six locks used. Undo to redraw.":"Draw an edit boundary first.";return;
    }
    if(mode==="color"&&g.zones.length>=6){message.textContent="Six guides used. Undo or clear to redraw.";return;}
    out.setPointerCapture(e.pointerId);drawing=true;line=[point(e,out)];
  };
  out.onpointermove=e=>{
    if(!drawing||!out.hasPointerCapture(e.pointerId))return;
    if(line.length>=256)line=line.filter((_,i)=>!(i%2));
    line.push(point(e,out));draw();
  };
  out.onpointerup=e=>{
    if(!drawing||!out.hasPointerCapture(e.pointerId))return;
    if(line.length>=3){
      remember();
      if(mode==="mask")g.points=line;
      else if(mode==="lock")(g.locks??=[]).push(line);
      else g.zones.push({color:color.value,points:line});
    }
    line=[];drawing=false;draw();
  };
  out.onlostpointercapture=()=>{line=[];drawing=false;draw();};
  select(g.memory?"lock":"mask");
  image.onload=()=>{
    if(!modal.isConnected)return;
    draw();loaded=true;review.disabled=false;
    if(previous?.auto)planGuide();
  };
  image.onerror=()=>{message.textContent="Cannot load the source image.";};
  image.src=ctx.media(v.file,1600);
  ctx.post("/ads/api/quality/plan",{name:p.name,created:p.created,rev:p.rev,id:sh.id,n:v.n,sha256:v.sha256,strategy:"edit"}).then(plan=>{
    across.hidden=!plan.cross_sources?.length;
    for(const r of plan.refs)reference.append(h("option",{value:r.id,selected:r.id===previous?.reference},r.name+(r.detail?" · "+r.detail.replaceAll("_"," "):"")));
  }).catch(e=>{message.textContent=e.message;});
}
