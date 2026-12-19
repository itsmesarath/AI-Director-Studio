import {h,btn} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const hint=t=>h("small",{},t);

export function workCard(ctx,stamp,initial,active){
  const card=box("dc-work");
  const query=new URLSearchParams({name:stamp.name,created:stamp.created});
  let timer,epoch=0;
  async function poll(pause=false){
    if(!active()||!card.isConnected)return;
    const token=++epoch;
    clearTimeout(timer);
    try{
      const data=pause
        ?await ctx.post("/ads/api/director/pause",{...stamp,started:initial.started})
        :await ctx.get("/ads/api/director/work?"+query);
      if(!active()||token!==epoch||!card.isConnected)return;
      if(data.work.started!==initial.started)throw Error("The active pass changed. Ask for production status.");
      paint(data.work);
    }catch(e){
      if(token===epoch)card.replaceChildren(hint(e.message),btn("Refresh",{onclick:()=>poll()}));
    }
  }
  function paint(w){
    const running=w.status==="running";
    card.replaceChildren(h("strong",{},running?"Production in progress":"Production · "+w.status),
      h("progress",{max:w.total||1,value:w.done||0,"aria-label":"Production steps completed"}),
      hint((w.done||0)+" / "+(w.total||0)+" steps · "+w.message),
      running?btn(w.stopping?"Pausing…":"Pause after current step",{disabled:w.stopping,onclick:()=>poll(true)}):
      btn("Refresh film",{onclick:()=>ctx.reload()}));
    if(running)timer=setTimeout(()=>poll(),2400);
  }
  paint(initial);
  return card;
}

export function memoryControls(ctx,stamp,checks,compact=false){
  if(!checks?.length)return null;
  const rows=box("dc-checks");
  const inputs=new Map();
  const info=h("small",{role:"status"},"Applies to new reviews across all films. Only category names are saved.");
  for(const item of [...checks].sort((a,b)=>Number(b.suggested)-Number(a.suggested))){
    const input=h("input",{type:"checkbox"});
    inputs.set(item.id,input);
    input.checked=item.enabled;
    input.addEventListener("change",async()=>{
      const enabled=input.checked;
      input.disabled=true;
      try{
        await ctx.post("/ads/api/director/memory",{...stamp,check:item.id,enabled});
        item.enabled=enabled;
        info.textContent=item.label+(enabled?" saved for future reviews.":" removed from future reviews.");
      }catch(e){input.checked=!enabled;info.textContent=e.message;}
      finally{input.disabled=false;}
    });
    rows.append(h("label",{},input,item.label,item.suggested?hint("Suggested"):null));
  }
  // A chat turn may predate a preference change made in a different project.
  if(ctx.get){
    for(const input of inputs.values())input.disabled=true;
    ctx.get("/ads/api/director/memory").then(data=>{
      for(const check of data.checks){
        const input=inputs.get(check.id);
        if(input){input.checked=check.enabled;input.disabled=false;}
      }
    }).catch(()=>{info.textContent="Cannot load current priorities. Ask for Director memory again.";});
  }
  const panel=box("dc-work",rows,info);
  return compact?h("details",{},h("summary",{},"Remember checks across films"),panel):panel;
}

export function correctionCard(ctx,stamp,r,go,run,completed){
  const clip=r.source==="clip";
  const text=h("textarea",{rows:3,maxlength:700,"aria-label":"Correction direction"},r.change);
  text.value=r.change;
  const launch=btn(clip?"Render one draft take":"Review correction",{main:true,onclick:()=>{
    const change=text.value.trim();
    if(!change||change.length>700){text.focus();return;}
    if(clip)return run("correct_run",{id:r.shot,n:r.version,sha256:r.sha256,view:r.view,change,confirm:"DRAFT_TAKE"});
    go("imageLoop",r.shot,{version:r.version,sha256:r.sha256,strategy:"feedback",
      feedback:{change,reference:r.reference,completed:job=>completed(job,change)}});
  }});
  return box("dc-work",h("strong",{},"Correction direction"),text,
    hint(clip?"Uses the current clip settings and opens a new take for review.":"The image loop checks this correction against the new draft."),
    box("dc-row",launch,btn("Open "+r.shot,{onclick:()=>go(clip?"reviewTake":"shot",r.shot,{version:r.version})})),
    memoryControls(ctx,stamp,r.checks,true));
}
