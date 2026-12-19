import {h,btn} from "./ui.js";
import {paint} from "./rehearsal.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const small=text=>h("small",{},text);
const strong=text=>h("strong",{},text);
const choices=items=>items.map(a=>[a.id,a.name]);
const hands=[["left","Left"],["right","Right"]];
const label=r=>r.id+"."+(r.index+1);
const time=f=>(f/24).toFixed(2)+" s";

export function controls(r){
  const people=r.actors.filter(a=>a.figure);
  const props=r.actors.filter(a=>!a.person);
  const q=r.cue;
  if(!q||!people.length)return [];
  const pair=people.length>1;
  const grips=[["none","No prop"],["hold","Hold"]];
  if(pair)grips.push(["tilt","Tilt toward partner"],["pass","Hand over"]);
  const touch=[["none","No gesture"],["wave","Wave"]];
  if(pair)touch.push(["join","Hold hands"],["reach","Join hands"],["release","Release hands"]);
  return [
    ["lead","Performer",choices(people)],
    pair&&["partner","Partner",choices(people.filter(a=>a.id!==q.lead))],
    ["pace","Footwork",[["script","Follow script"],["still","Plant feet"],["walk","Walk"],["brisk","Brisk walk"]]],
    q.grip!=="pass"&&["touch",q.grip==="none"?"Gesture":"Free hand",touch],
    props.length&&["grip","Prop action",grips],
    q.grip!=="none"&&["prop","Prop",choices(props)],
    ["hand",q.grip==="none"?"Gesture hand":"Grip hand",hands],
    q.grip==="pass"&&["receive","Receiving hand",hands]
  ].filter(Boolean);
}
export function changeCue(r,field,value){
  const q={...r.cue,[field]:value};
  if(field==="lead"&&q.partner===q.lead)q.partner=r.cue.lead;
  if(q.grip==="none")q.prop="";
  else if(!q.prop)q.prop=r.actors.find(a=>!a.person)?.id||"";
  if(q.grip==="pass")q.touch="none";
  return q;
}

export function choreography(ctx,sid){
  let p=ctx.S.data.project;
  let data,frame=0,raf=0,started=0,busy=false,dirty=false;
  const cuts=p.scenes.flatMap(sc=>sc.shots.flatMap(id=>(p.shots[id]?.cuts||[]).map((c,i)=>
    [id+"/"+i,id+"."+(i+1)+"  ·  "+(p.shots[id].title||c.subject||c.size)])));
  let key=cuts.find(([k])=>k===sid+"/0")?.[0]||cuts[0]?.[0];
  const status=h("small",{role:"status",cls:"ch-status"});
  const panel=box("ch-panel");
  const save=btn("Save choreography",{main:true,onclick:()=>persist(false)});
  const clear=btn("Remove saved cue",{onclick:()=>persist(true)});
  const close=btn("Close",{onclick:()=>{pause();modal.remove();}});
  const modal=ctx.dialog("Intelligent shot choreography",panel,[status,clear,close,save],{stay:true});
  const here=()=>modal.isConnected&&ctx.S.name===p.name;
  const stamp=()=>({name:p.name,created:p.created,rev:p.rev,key});
  const canvas=h("canvas",{"aria-label":"Contact rehearsal"});
  const play=btn("Play",{onclick:toggle});
  const clock=small("");
  const range=h("input",{type:"range","aria-label":"Rehearsal frame",min:0,step:1,oninput:()=>{pause();draw(+range.value);}});
  const select=h("select",{"aria-label":"Directed cut",onchange:()=>load(select.value)},
    cuts.map(([value,name])=>h("option",{value},name)));
  const reset=btn("Reset edits",{quiet:true,onclick:()=>load(key)});
  const head=box("ch-head",select,reset);
  const tools=box("ch-tools");
  const board=box("ch-board",canvas,box("ch-transport",play,range,clock));
  panel.append(head,box("ch-grid",board,tools));
  function pause(){
    cancelAnimationFrame(raf);
    raf=0;
    play.firstChild.textContent="Play";
  }
  function draw(f){
    const r=data.row;
    frame=Math.max(0,Math.min(f,r.spec.frames-1));
    range.value=frame;
    clock.textContent=time(frame)+" / "+time(r.spec.frames);
    paint(canvas.getContext("2d"),data,r,frame,true,{x:0,y:0,scale:1});
  }
  function tick(now){
    if(!here()){pause();return;}
    draw(Math.floor((now-started)*24/1000)%data.row.spec.frames);
    raf=requestAnimationFrame(tick);
  }
  function toggle(){
    if(raf){pause();return;}
    started=performance.now()-1000*frame/24;
    play.firstChild.textContent="Pause";
    raf=requestAnimationFrame(tick);
  }
  function sync(message){
    const r=data?.row;
    panel.inert=busy;
    select.disabled=busy||dirty;
    reset.disabled=!dirty;
    close.disabled=busy;
    clear.hidden=!r?.saved&&!r?.staleCue;
    clear.disabled=busy||dirty||r?.locked;
    save.disabled=busy||!r?.direction||!r.reachable||r.locked||(!dirty&&r.saved);
    close.firstChild.textContent=dirty?"Discard & close":"Close";
    status.textContent=message||(r?.locked?"Locked scene or kept take · Preview only":
      dirty?"Unsaved · Save or reset before switching cuts.":r?.saved?"Saved for future clips":
      "Preview only · Save to use in future clip prompts.");
  }
  function render(){
    const r=data.row,q=r.cue;
    [canvas.width,canvas.height]=data.size;
    range.max=r.spec.frames-1;
    select.value=key;
    tools.replaceChildren(box("ch-line",strong(label(r)+"   /   "+r.size),
      small(dirty?"Edited":r.staleCue?"Shot changed":r.saved?"Saved":r.direction?"From script":"Manual")),
      box("ch-action",r.action));
    if(!q){
      tools.append(box("ch-hint","Choose a wider cut with a visible performer. Detail shots and hidden performers have no full-body guide."));
      draw(0);return;
    }
    const fields=box("ch-fields");
    for(const [field,title,options] of controls(r)){
      const input=h("select",{"aria-label":title,onchange:()=>load(key,changeCue(r,field,input.value))},
        options.map(([value,name])=>h("option",{value},name)));
      input.value=q[field];
      fields.append(h("label",{},title,input));
    }
    tools.append(fields);
    if(["wave","reach","release"].includes(q.touch)||["pass","tilt"].includes(q.grip)){
      const at=small("");
      const beat=h("input",{type:"range","aria-label":"Gesture timing",min:15,max:85,step:1,value:q.at,
        oninput:()=>{pause();at.textContent=time(+beat.value*r.spec.frames/100)+" into cut";},
        onchange:()=>load(key,changeCue(r,"at",+beat.value))});
      at.textContent=time(q.at*r.spec.frames/100)+" into cut";
      tools.append(box("ch-beat",box("ch-line",strong("Gesture timing"),at),beat));
    }
    for(const warning of r.warnings)tools.append(box("ch-alert",warning));
    tools.append(box("ch-hint",small("CLIP DIRECTION"),r.direction||"Choose a gesture, a prop action or a walking pace."));
    draw(Math.round((r.spec.frames-1)*Math.min(.96,q.at/100+(q.grip==="tilt"?.2:0))));
  }
  async function load(next,cue,message){
    pause();busy=true;sync("Solving movement…");
    const scroll=tools.scrollTop;
    try{
      const answer=await ctx.post("/ads/api/cinema/choreography",{...stamp(),key:next,cue});
      if(!here())return;
      data=answer;key=next;dirty=!!cue;
      render();
      tools.scrollTop=dirty?scroll:0;
      busy=false;sync(message);
    }catch(e){select.value=key;busy=false;sync(e.message);}
  }
  async function persist(remove){
    pause();busy=true;sync("Saving choreography…");
    try{
      await ctx.post("/ads/api/cinema/choreography/save",{...stamp(),clear:remove,cue:remove?undefined:data.row.cue});
      await ctx.reload();
      if(!here())return;
      p=ctx.S.data.project;
      await load(key,null,remove?"Saved cue removed.":"Choreography saved.");
    }catch(e){busy=false;sync(e.message);}
  }
  if(key)load(key);
  else{panel.replaceChildren(small("Direct the shots first."));sync("No directed cuts.");}
}
