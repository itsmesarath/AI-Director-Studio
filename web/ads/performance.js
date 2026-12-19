import {h,btn} from "./ui.js";
import {drawPerformance} from "./acting.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const small=text=>h("small",{},text);
const strong=text=>h("strong",{},text);
const time=t=>t.toFixed(2)+" s";
const others=(cast,id)=>Object.entries(cast).filter(([k])=>k!==id);
const expressions={neutral:"Neutral",warmth:"Small smile",joy:"Joy",concern:"Concern",surprise:"Surprise",
  sadness:"Sadness",tears:"Eyes well up",resolve:"Resolve",relief:"Relief"};
const breaths={quiet:"Barely visible",even:"Even",catch:"Catch breath",release:"Slow exhale"};

export function fields(data){
  const q=data.play.cue;
  const gaze={script:"Follow script",ahead:"Ahead",left:"Screen left",right:"Screen right",up:"Up",down:"Down"};
  if(others(data.cast,q.actor).length)gaze.partner="Look toward";
  if(others(data.visible,q.actor).length&&!["CU","ECU","MCU"].includes(data.size))gaze.mutual="Meet eyes";
  const targets=others(q.gaze==="mutual"?data.visible:data.cast,q.actor);
  return [
    ["actor","Performer",Object.entries(data.visible)],
    ["expression","Expression",Object.entries(expressions)],
    ["gaze","Gaze",Object.entries(gaze)],
    ["strength","Intensity",[[1,"Subtle"],[2,"Natural"],[3,"Pronounced"]]],
    ["breath","Breathing",Object.entries(breaths)],
    ["blink","Blink",Object.entries({none:"None",before:"Before beat",after:"After response"})],
    ["partner","mutual"].includes(q.gaze)&&["target","Look at",targets]
  ].filter(Boolean);
}
export function delayLimit(seconds,beat){
  return Math.min(1000,Math.floor(1000*(seconds*(1-beat/100)-Math.min(.12,seconds*.15))+.00001));
}
export function change(data,key,value){
  const q={...data.play.cue,[key]:value};
  const targets=others(q.gaze==="mutual"?data.visible:data.cast,q.actor);
  if(!["partner","mutual"].includes(q.gaze))q.target="";
  else if(!targets.some(([id])=>id===q.target))q.target=targets[0]?.[0]||"";
  q.delay=Math.min(q.delay,delayLimit(data.play.seconds,q.beat));
  return q;
}

export function performanceDirection(ctx,sid){
  let p=ctx.S.data.project,data,raf=0,start,frame=0,busy=false,dirty=false;
  const cuts=p.scenes.flatMap(sc=>sc.shots.flatMap(id=>(p.shots[id]?.cuts||[]).map((c,i)=>
    [id+"/"+i,id+"."+(i+1)+"  ·  "+(p.shots[id].title||c.subject||c.size)])));
  let key=cuts.find(([k])=>k===sid+"/0")?.[0]||cuts[0]?.[0];
  const status=h("small",{role:"status",cls:"ch-status"});
  const panel=box("ch-panel pf-panel");
  const save=btn("Save performance",{main:true,onclick:()=>persist(false)});
  const clear=btn("Remove saved cue",{onclick:()=>persist(true)});
  const close=btn("Close",{onclick:()=>{pause();modal.remove();}});
  const modal=ctx.dialog("AI performance direction",panel,[status,clear,close,save],{stay:true});
  const here=()=>modal.isConnected&&ctx.S.name===p.name;
  function stamp(k){
    const [id,index]=k.split("/");
    return {name:p.name,created:p.created,rev:p.rev,id,index:+index};
  }
  const select=h("select",{"aria-label":"Performance cut",onchange:()=>load(select.value)},
    cuts.map(([value,name])=>h("option",{value},name)));
  const reset=btn("Reset edits",{quiet:true,onclick:()=>load(key)});
  const canvas=h("canvas",{width:960,height:640,"aria-label":"Expression guide"});
  const play=btn("Play",{onclick:toggle});
  const clock=small(""),phase=small(""),who=strong("");
  const range=h("input",{type:"range","aria-label":"Performance frame",min:0,step:1,oninput:()=>{pause();draw(+range.value);}});
  const markers=box("pf-markers");
  const prompt=h("details",{cls:"ch-hint pf-prompt"});
  prompt.open=window.innerHeight>=820;
  const board=box("ch-board",box("ch-line",who,phase),canvas,markers,box("ch-transport",play,range,clock),prompt);
  const tools=box("ch-tools");
  panel.append(box("ch-head",select,reset),box("ch-grid",board,tools));
  function pause(){
    cancelAnimationFrame(raf);raf=0;
    play.firstChild.textContent="Play";
  }
  function draw(f){
    frame=Math.max(0,Math.min(f,data.frames-1));
    const t=frame/24,r=data.play;
    range.value=frame;
    clock.textContent=time(t)+" / "+time(r.seconds);
    phase.textContent=t>=r.response?expressions[r.cue.expression]:t>=r.beat?"Hesitation":r.held?"Holding gaze":"Anticipation";
    drawPerformance(canvas,r,t);
  }
  function tick(now){
    if(!here()){pause();return;}
    const next=Math.floor((now-start)*.024)%data.frames;
    if(next!==frame)draw(next);
    raf=requestAnimationFrame(tick);
  }
  function toggle(){
    if(raf){pause();return;}
    start=performance.now();
    draw(0);play.firstChild.textContent="Pause";raf=requestAnimationFrame(tick);
  }
  function sync(message){
    panel.inert=busy;
    select.disabled=busy||dirty;
    reset.disabled=!dirty;
    clear.hidden=!data?.saved&&!data?.stale;
    clear.disabled=busy||dirty||data?.locked;
    save.disabled=busy||!data?.play||data.locked||(!dirty&&data.saved);
    close.firstChild.textContent=dirty?"Discard & close":"Close";
    status.textContent=message||(data?.locked?"Locked scene or kept take · Preview only":
      dirty?"Unsaved · Save or reset before switching cuts.":data?.saved?"Saved for future clips":
      data?.stale?"Cut changed · Review before saving again.":"Preview only · Save to use in future clip prompts.");
  }
  function render(){
    const r=data.play;
    select.value=key;
    tools.replaceChildren(box("ch-line",strong(key.split("/")[0]+"   /   "+data.size),
      small(dirty?"Draft":data.stale?"Cut changed":data.saved?"Saved":"From script")),box("ch-action",data.action));
    board.hidden=!r;
    if(!r){
      tools.append(box("ch-hint","No visible face identified. Choose a cut with a named performer and visible facial detail."));
      return;
    }
    const q=r.cue;
    const ai=btn("Suggest with local AI",{onclick:()=>load(key,{actor:q.actor,ai:true,model:data.model})});
    ai.disabled=!data.model;
    tools.append(box("ch-line",ai,small(data.model||"Choose a local model in Settings")));
    const grid=box("ch-fields");
    for(const [field,title,options] of fields(data)){
      const input=h("select",{"aria-label":title,onchange:()=>load(key,field==="actor"?{actor:input.value}:
        {cue:change(data,field,field==="strength"?+input.value:input.value)})},
        options.map(([value,label])=>h("option",{value},label)));
      input.value=q[field];
      grid.append(h("label",{},title,input));
    }
    tools.append(grid);
    function slider(field,title,min,max,format){
      const label=small(format(q[field]));
      const input=h("input",{type:"range","aria-label":title,min,max,step:1,value:q[field],
        oninput:()=>{pause();label.textContent=format(+input.value);},
        onchange:()=>load(key,{cue:change(data,field,+input.value)})});
      tools.append(box("ch-beat",box("ch-line",strong(title),label),input));
    }
    slider("beat","Attention beat",5,75,v=>time(v*r.seconds/100)+" into cut");
    slider("delay","Hesitation",0,delayLimit(r.seconds,q.beat),v=>v+" ms");
    prompt.replaceChildren(h("summary",{},"Clip prompt · Shot time"),r.words);
    who.textContent=q.gaze==="mutual"?(r.dx<0?r.target+"  ·  "+r.name:r.name+"  ·  "+r.target):r.name;
    range.max=data.frames-1;
    const marker=(title,t)=>btn(title+"  "+time(t),{quiet:true,onclick:()=>{pause();draw(Math.round(t*24));}});
    markers.replaceChildren(marker("Beat",r.beat),marker("Response",r.response));
    if(r.blink!=null)markers.append(marker("Blink",r.blink));
    draw(Math.round((r.response+.52)*24));
  }
  async function load(next,edit={},message){
    if(busy)return;
    const scroll=tools.scrollTop;
    const focus=document.activeElement?.getAttribute("aria-label");
    pause();busy=true;sync(edit.ai?"Directing with "+edit.model+"…":"Reading cut…");
    try{
      const answer=await ctx.post("/ads/api/cinema/performance",{...stamp(next),...edit});
      if(!here())return;
      data=answer;key=next;dirty=!!(edit.cue||edit.ai||edit.actor);
      render();busy=false;sync(message);
      if(dirty&&focus)Array.from(tools.querySelectorAll("[aria-label]")).find(el=>el.getAttribute("aria-label")===focus)?.focus({preventScroll:true});
      tools.scrollTop=dirty?scroll:0;
    }catch(e){
      if(data)render();
      select.value=key;busy=false;sync(e.message);
    }
  }
  async function persist(remove){
    if(busy)return;
    pause();busy=true;close.disabled=true;sync("Saving performance…");
    try{
      await ctx.post("/ads/api/cinema/performance/save",{...stamp(key),clear:remove,cue:remove?undefined:data.play.cue});
      await ctx.reload();
      if(!here())return;
      p=ctx.S.data.project;
      busy=false;await load(key,{},remove?"Saved cue removed.":"Performance saved.");
    }catch(e){busy=false;sync(e.message);}
    finally{close.disabled=false;}
  }
  if(key)load(key);
  else{panel.replaceChildren(small("Direct the shots first."));sync("No directed cuts.");}
}
