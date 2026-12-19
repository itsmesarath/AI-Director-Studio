import {h,btn} from "./ui.js";
import {drawPerformance} from "./acting.js";

const box=(cls,...nodes)=>h("div",{cls},nodes);
const small=text=>h("small",{},text);
const strong=text=>h("strong",{},text);
const mood=k=>({neutral:"Calm",warmth:"Smile",joy:"Joy",concern:"Concern",surprise:"Surprise",
  sadness:"Sadness",tears:"Eyes well up",resolve:"Resolve",relief:"Relief"})[k];
export const cutName=key=>key.split("/")[0]+"."+(Number(key.split("/")[1])+1);
export function arcLabel(row){
  if(!row.play)return row.motion?"Gesture":row.camera?.camera?"Camera move":row.camera?"Focus":"Review";
  const a=row.previous?.emotion,b=row.play.cue.expression;
  if(a===b)return "Hold · "+mood(b);
  return a?mood(a)+" → "+mood(b):mood(b);
}
export function summary(data){
  const chosen=data.rows.filter(r=>r.included);
  return {count:chosen.length,actors:new Set(chosen.filter(r=>r.play).map(r=>r.play.cue.actor)).size,
    gestures:chosen.filter(r=>r.motion).length};
}

export function shotAlerts(visuals){
  return Object.keys(visuals).filter(id=>visuals[id].risks.length);
}
function opening(ctx,p,id,info){
  const refs=box("ud-refs");
  function image(src,alt){
    return h("img",{src,alt,loading:"lazy",onerror:e=>e.target.replaceWith(small("Preview unavailable"))});
  }
  for(const slot of info.images){
    const ref=slot.refs[0];
    const title=slot.composite?"Blocking collage":ref.name;
    const details=slot.composite?slot.refs.map(v=>v.name).join(" · "):
      [ref.detail?.replaceAll("_"," "),ref.n?"v"+ref.n:""].filter(Boolean).join(" · ");
    const query=new URLSearchParams({name:p.name,id,rev:p.rev});
    let src;
    if(slot.composite)src="/ads/api/shot/blocking_preview?"+query+"&automatic=1";
    else if(ref.file)src=ref.cropped?"/ads/api/shot/detail_preview?"+query+"&index="+(slot.position-1):ctx.media(ref.file,180);
    refs.append(box("ud-ref",src?image(src,title):small("—"),
      box("ud-caption",strong(slot.position+"  ·  "+title),small(details))));
  }
  for(const v of info.ratios){
    refs.append(small(v.name+" / "+v.reference+" · Target "+Math.round(v.target*100)+"%"+
      (v.measured!=null?" · Staged "+Math.round(v.measured*100)+"%":"")));
  }
  for(const text of info.actions)refs.append(small(text));
  return h("details",{cls:"ud-details",open:true},
    h("summary",{},info.guide+" · "+info.images.length+" inputs for "+id),refs);
}

export function directFilm(ctx,sid){
  let p=ctx.S.data.project,data,active,request=0,raf=0,working=false;
  const defaults={skip:[],answers:{},beats:{}};
  let options={scene:null,movement:true,camera:true,...defaults};
  const panel=box("ch-panel ed-panel ud-panel"),status=h("small",{cls:"ch-status",role:"status"});
  const list=box("ed-list"),stage=box("ed-stage"),stats=small(""),source=strong("");
  const apply=btn("Apply direction",{main:true,onclick:()=>save(false)});
  const undo=btn("Undo last pass",{onclick:()=>save(true)});
  const close=btn("Close",{onclick:()=>{stop();modal.remove();}});
  const model=btn("Ask local AI",{onclick:()=>ask()});
  const script=btn("Use script now",{onclick:()=>{request++;sync("Script plan ready. The local request may finish in the background.");}});
  const modal=ctx.dialog("Direct with AI",panel,[status,undo,close,apply],{stay:true});
  const here=()=>modal.isConnected&&ctx.S.name===p.name;
  const stamp=()=>({name:p.name,created:p.created,rev:p.rev});
  const scope=h("select",{"aria-label":"Direction scope",onchange:()=>load({...options,...defaults,scene:scope.value||null},true)},
    h("option",{value:""},"Whole film"),p.scenes.map(s=>h("option",{value:s.id},"Scene "+s.id+" · "+(s.title||s.place||""))));
  const motion=h("input",{type:"checkbox",checked:true,onchange:()=>load({...options,movement:motion.checked})});
  const camera=h("input",{type:"checkbox",checked:true,onchange:()=>load({...options,camera:camera.checked})});
  const alerts=btn("Review flags",{quiet:true,onclick:()=>{
    const ids=shotAlerts(data.visuals);
    const next=ids[(ids.indexOf(active?.split("/")[0])+1)%ids.length];
    const item=list.querySelector('[data-cut="'+next+'/0"]');
    item?.click();item?.scrollIntoView({block:"nearest"});
  }});
  const tools=box("ed-options",scope,h("label",{},camera,"Camera & light"),h("label",{},motion,"Gestures"),model,script);
  panel.append(tools,box("ch-line",source,stats,alerts),box("ed-grid",list,stage));

  function stop(){cancelAnimationFrame(raf);raf=0;}
  function sync(message,busy=false,thinking=false){
    working=busy;
    scope.disabled=motion.disabled=camera.disabled=busy;
    alerts.disabled=busy&&!thinking;
    alerts.hidden=!data||!shotAlerts(data.visuals).length;
    undo.hidden=!data?.undo;
    undo.disabled=busy;
    apply.disabled=busy||!data?.rows.some(r=>r.included);
    list.inert=busy&&!thinking;
    for(const button of stage.querySelectorAll(".ud-fix button"))button.disabled=busy;
    for(const input of list.querySelectorAll("input:not([data-saved])"))input.disabled=busy;
    model.hidden=thinking||!data?.model||!data.pending;
    model.disabled=busy;
    script.hidden=!thinking;
    status.textContent=message||"Applies to future prompts. References and blocking resolve at render time.";
  }
  function correction(id,task){
    const draft=task.action==="prepare",library=task.action==="library";
    const text=draft?"Prepare Library draft":library?"Open Library draft":"Link to "+id;
    const hint=draft?"Create the state description now. Generate and approve the image in Library.":
      library?"Generate and approve this version before linking it.":"Use the approved version in this shot now.";
    const button=btn(text,{disabled:working,onclick:async()=>{
      if(working)return;
      if(library){
        stop();modal.remove();ctx.S.folder=p.library[task.target]?.base||null;
        ctx.setTab("library");ctx.select("item",task.target);return;
      }
      close.disabled=true;sync("Checking the reference…",true);
      try{
        await ctx.post("/ads/api/continuity/autonomous",{...stamp(),id,item:task.item,key:task.key});
        await ctx.reload();
        if(!here())return;
        p=ctx.S.data.project;
        await load(options,false,draft?"Library draft prepared.":"Approved reference linked to "+id+".");
      }catch(e){sync(e.message);}
      finally{close.disabled=false;}
    }});
    return box("ch-hint ud-fix",box("ch-line",strong(task.name+" · "+task.state),button),
      h("div",{},hint+(library?"":" Separate from Undo last pass.")));
  }
  function focus(row){
    stop();active=row.key;
    for(const el of list.querySelectorAll("[data-cut]"))el.setAttribute("aria-pressed",String(el.dataset.cut===active));
    const r=row.play;
    const info=data.visuals[row.id],cam=data.cameras[row.key];
    stage.replaceChildren(box("ch-line",strong(cutName(row.key)+"   /   "+(row.name||"Opening")),small(cam?.role||row.source)),
      box("ch-action",row.action));
    if(row.warning)stage.append(box("ch-alert",row.warning));
    for(const risk of info.risks)stage.append(box("ch-alert",(risk.stop?"Before rendering · ":"")+risk.text));
    for(const task of info.fixes||[])stage.append(correction(row.id,task));
    if(cam){
      const direction=cam.changes.camera||cam.current||"Follow script";
      stage.append(h("details",{cls:"ud-details",open:!!row.camera},
        h("summary",{},"Camera · "+direction),
        box("ud-caption",small(cam.why),cam.changes.look||"")));
    }
    if(info.images.length||info.actions.length)stage.append(opening(ctx,p,row.id,info));
    if(r){
      const canvas=h("canvas",{cls:"pf-guide",width:660,height:440,"aria-label":"Expression rehearsal"});
      const play=btn("Rehearse",{onclick:()=>{
        if(raf){stop();play.firstChild.textContent="Rehearse";return;}
        const start=performance.now();
        play.firstChild.textContent="Pause";
        function tick(now){
          if(!here()||!canvas.isConnected){stop();return;}
          const t=Math.max(0,now-start)/1000;
          drawPerformance(canvas,r,Math.min(t,r.seconds));
          if(t<r.seconds)raf=requestAnimationFrame(tick);
          else{raf=0;play.firstChild.textContent="Rehearse";}
        }
        raf=requestAnimationFrame(tick);
      }});
      stage.append(canvas,box("ch-line",play,small(row.previous?"Continues from "+cutName(row.previous.key):"New beat")));
      drawPerformance(canvas,r,Math.min(r.seconds,r.response+.45));
    }
    if(row.motion||r)stage.append(box("ch-hint",small("PERFORMANCE  /  "+row.source),[row.motion,r?.words].filter(Boolean).join(" ")));
    stage.scrollTop=0;
  }
  function render(reset){
    const s=summary(data),scroll=list.scrollTop;
    const proposals=new Map(data.rows.map(row=>[row.key,row]));
    const timeline=data.timeline.map(row=>typeof row==="string"?proposals.get(row):row);
    stats.textContent=s.count?s.count+" selected · "+s.actors+" performers · "+s.gestures+" gestures":
      timeline.filter(r=>r.readonly).length+" saved · No changes selected";
    source.textContent=Object.keys(data.answers).length?"Local · "+data.model:"Script plan";
    const count=shotAlerts(data.visuals).length;
    alerts.firstChild.textContent="Review "+count+(count===1?" shot":" shots");
    scope.value=options.scene||"";motion.checked=options.movement;camera.checked=options.camera;
    list.replaceChildren();stage.replaceChildren();stop();
    let scene;
    for(const row of timeline){
      if(row.scene!==scene){
        scene=row.scene;
        const sc=p.scenes.find(s=>s.id===scene);
        list.append(box("ed-scene",strong("Scene "+scene),small(sc?.turn||sc?.title||"")));
      }
      const input=row.source==="Review"?box("ud-placeholder"):h("input",{type:"checkbox","aria-label":(row.readonly?"Saved ":"Include ")+cutName(row.key),
        "data-saved":row.readonly,disabled:row.readonly,checked:row.included||row.readonly,
        onchange:()=>{
          const skip=new Set(options.skip);
          if(input.checked)skip.delete(row.key);else skip.add(row.key);
          active=row.key;load({...options,skip:[...skip]});
        }});
      const flag=!!data.visuals[row.id].risks.length||!!row.warning;
      const note=arcLabel(row);
      list.append(box("ed-row",input,h("button",{type:"button","data-cut":row.key,onclick:()=>focus(row)},
        small(cutName(row.key)),strong(row.name||"Opening"),
        h("span",{cls:flag?"ed-warn":""},(flag?"Check · ":"")+(note==="Review"?data.visuals[row.id].guide:note)))));
    }
    if(!timeline.length){
      list.append(box("ch-hint",data.total?"No new cues for this selection.":"Direct shots in Story first."));
    }else{
      const first=(!reset&&timeline.find(r=>r.key===active))||timeline.find(r=>r.id===sid)||timeline[0];
      focus(first);
      if(!reset)list.scrollTop=scroll;
      else list.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:"nearest"});
    }
    list.append(box("ed-note",small(timeline.length+" cuts reviewed · "+data.rows.filter(r=>r.included&&r.camera).length+" camera or lighting changes")));
  }
  async function ask(){
    if(working||!data?.model||!data.pending)return;
    const seq=++request;
    sync("Reading the film with "+data.model+" locally…",true,true);
    try{
      const answer=await ctx.post("/ads/api/cinema/direct",{...stamp(),...options,ai:true,model:data.model});
      if(!here()||seq!==request)return;
      data=answer;options={...options,answers:data.answers,beats:data.beats};render(false);sync();
    }catch(e){
      if(here()&&seq===request)sync("Showing the script plan. "+e.message);
    }
  }
  async function load(next,auto=false,message){
    const seq=++request;
    sync("Checking the sequence…",true);
    try{
      const answer=await ctx.post("/ads/api/cinema/direct",{...stamp(),...next});
      if(!here()||seq!==request)return;
      data=answer;options=next;render(auto);sync(message);
      if(auto&&!data.undo)await ask();
    }catch(e){
      if(here()&&seq===request){
        if(data)render(false);
        sync(e.message);
      }
    }
  }
  async function save(reverse){
    if(working)return;
    close.disabled=true;sync("Saving direction…",true);
    try{
      const answer=await ctx.post("/ads/api/cinema/direct/apply",{...stamp(),...options,token:data.token,undo:reverse});
      await ctx.reload();
      if(!here())return;
      p=ctx.S.data.project;
      await load({...options,...defaults},false,(reverse?"Restored ":"Directed ")+answer.changed+" cuts.");
    }catch(e){sync(e.message);}
    finally{close.disabled=false;}
  }
  load(options,true);
}
