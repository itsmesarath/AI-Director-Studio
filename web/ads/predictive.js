import {h,btn} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const note=text=>h("small",{},text);
const bold=text=>h("strong",{},text);
const pct=x=>(x*100).toFixed(1)+"%";
const owner=(p,key)=>p.library[key]?.name||key;
const detail=text=>text?.replaceAll("_"," ")||"Full design";
export const concerns=card=>!!(card.blocked||card.risks.length);
export const directed=card=>!!(card.director?.actions.length||card.director?.variants.length||card.lessons?.length||card.interaction?.guidance||card.visual_states?.length);
function learned(card){
  return card.lessons?.length?box("pc-fix",bold("Learned guidance"),card.lessons.map(r=>
    note(r.origin+(r.takes?" · Take "+r.takes.join(", "):" · v"+r.n)+" — "+r.text))):null;
}
export const needsDecision=m=>!!m.card?.prediction?.confirm&&m.predictionAck!==m.card.prediction.key;

export function stateLine(p,prop){
  const who=k=>owner(p,k);
  const from=prop.owner,to=prop.end_owner;
  const states=[prop.entry,prop.exit!==prop.entry?prop.exit:""].filter(Boolean).join(" → ");
  return [states,from?who(from)+(to&&to!==from?" → "+who(to):""):""].filter(Boolean).join("  ·  ");
}
export function pictureNames(p,slot){
  if(slot.composite)return "Blocking collage";
  if(slot.layout)return "Layout "+slot.layout;
  if(slot.anchor)return "Scene reference · "+slot.anchor;
  const name=slot.item?owner(p,slot.item):slot.name||"Opening";
  if(slot.detail_of)return name+" · footwear from picture "+slot.detail_of;
  return name+(slot.owner_of?" · owner of picture "+slot.owner_of:slot.design_of?" · prop in collage":slot.detail?" · "+detail(slot.detail):"");
}
function issues(card){
  return [card.blocked?box("pc-risk",card.blocked):null,...card.risks.map(r=>box("pc-risk",r.text))];
}
function ratios(card){
  return card.ratios.map(r=>box("pc-ratio",bold(pct(r.target)),note(r.name+" relative to "+r.reference+" at equal depth"+
    (r.measured==null?"":" · Guide "+pct(r.measured)))));
}
// The diagram and the optional Sculta assembly use the same projected joints as image 1.
// Depth separates the arms from the torso for inspection. It is not measured scene depth.
function poseParts(pose){
  const parts=[];
  const point=(x,y,z=0)=>[x,y,z];
  const add=(a,b,r,role)=>parts.push({a,b,r,role});
  for(const a of pose.actors){
    const {x,feet:y,height:h}=a;
    const at=(u,v)=>point(x+u*h,y-v*h);
    const neck=a.small ? .74:.80;
    add(at(0,neck),at(0,.52),h*.066,"body");
    add(at(0,(neck+1)/2),null,h*(1-neck)*.43,"body");
    for(const s of [-1,1]){
      add(at(0,neck),at(s*.104,neck),h*.026,"body");
      add(at(s*.044,.52),at(s*.065,.02),h*.031,"body");
    }
    for(const arm of a.arms){
      const pts=arm.points.map(([u,v],i)=>point(u,v,i===0?0:i===1?h*.05:pose.height*.05));
      for(let i=1;i<4;i++)add(pts[i-1],pts[i],h*.019,"arm");
      add(pts[1],null,h*.025,"arm");
      add(pts[3],null,h*.033,"contact");
    }
  }
  if(pose.shaft){
    const {top:[x,y],base:[,bottom]}=pose.shaft,h=bottom-y;
    const pole=(u,v)=>point(x+u*h,y+v*h,pose.height*.05);
    add(pole(0,0),pole(0,1),h*.009,"prop");
    for(const s of [-1,1])add(pole(0,0),pole(s*.48,.24),h*.012,"prop");
  }
  return parts;
}

export function scultaPose(pose){
  // Export only generated names and numeric literals. Keep project text out of executable scripts.
  const scale=2/Math.max(...pose.actors.map(a=>a.height));
  const num=n=>(n*scale).toFixed(5);
  const xyz=([x,y,z])=>[x-pose.width/2,-z,pose.height-y].map(num).join(",");
  const colors={body:"0.34,0.42,0.54",arm:"0.51,0.81,0.85",contact:"1,0.60,0.15",prop:"0.71,0.59,0.96"};
  return poseParts(pose).map(({a,b,r,role},i)=>{
    const shape=b?"tube([("+xyz(a)+"),("+xyz(b)+")], r="+num(r)+")":"sphere("+num(r)+") | move("+xyz(a)+")";
    return role+i+" = "+shape+" | color("+colors[role]+")";
  }).join("\n")+"\n";
}

function posePreview(card){
  const parts=poseParts(card.pose);
  const make=(tag,attrs)=>{
    const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
    return el;
  };
  const extent=i=>parts.flatMap(({a,b})=>[a[i],(b||a)[i]]);
  const x=extent(0),y=extent(1),pad=Math.max(...parts.map(p=>p.r))*1.6;
  const span=v=>Math.max(...v)-Math.min(...v)+pad*2;
  const svg=make("svg",{role:"img","aria-label":"Opening pose with hand contacts highlighted",
    viewBox:[Math.min(...x)-pad,Math.min(...y)-pad,span(x),span(y)].join(" ")});
  for(const {a,b,r,role} of parts.sort((p,q)=>Number(p.role==="contact")-Number(q.role==="contact"))){
    const color={arm:"var(--ink, currentColor)",contact:"var(--mark)",prop:"var(--mark)",body:"currentColor"}[role];
    svg.append(b?make("line",{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:color,"stroke-width":2*r,
      "stroke-linecap":"round",opacity:role==="body" ? .48:1}):make("circle",{cx:a[0],cy:a[1],r,fill:color,opacity:role==="body" ? .48:1}));
  }
  function save(){
    const href=URL.createObjectURL(new Blob([scultaPose(card.pose)],{type:"text/plain"}));
    h("a",{href,download:card.id+"-pose.sculta"}).click();
    setTimeout(()=>URL.revokeObjectURL(href),30000);
  }
  return box("pc-pose",svg,box("",bold("Pose guide · Image 1"),note(card.pose.version>=2?
    "Finger placement and wrist angles guide the opening still. Check the rendered hands in Anatomy.":"Arm positions and contact points guide the opening still."),
    btn("Export Sculta pose",{onclick:save,title:"Open the .sculta file with Sculta eval --scene for a 3D preview"})));
}

export function interactionPlan(p,card){
  const plan=card.interaction;
  if(!plan?.guidance)return null;
  const side=h=>h==="both"?"both hands":h?h+" hand":"hand unspecified";
  const gesture={joined:"Hands joined",apart:"Hands apart",linked:"Arms linked"}[plan.contact];
  const row=(what,who,origin)=>box("pc-heading",bold(what),note(who),origin?note(origin):null);
  return h("details",{cls:"pc-fix pc-interaction"},
    h("summary",{}, "Opening interaction · "+[gesture,...plan.grips.map(g=>owner(p,g.item))].filter(Boolean).join(" / ")),
    card.source!=="built"?note("Planning reference only. Saved wording stays in use."):null,
    card.pose && card.source==="built"?posePreview(card):null,
    plan.grips.map(g=>row(owner(p,g.item),owner(p,g.owner)+" · "+side(g.hand),g.origin)),
    plan.hands.length?row("Contact",plan.hands.map(v=>owner(p,v.person)+" · "+(v.hand?side(v.hand):"free hand")).join(" ↔ ")):null,
    note(plan.guidance));
}
function visualStates(card){
  if(!card.visual_states?.length)return null;
  return h("details",{cls:"pc-fix"},h("summary",{},"Visual memory · "+card.visual_states.map(r=>r.name).join(", ")),
    card.visual_states.map(r=>box("pc-heading",bold(r.name),Object.values(r.states).map(a=>note(a.value+" · "+a.shot+" "+a.phase+" · "+a.source)))),
    note("Edit in Film memory → Continuity."+(card.source==="built"?"":" Saved wording stays in use.")));
}
export function predictionCard(ctx,m){
  const card=m.card?.prediction;
  if(!card)return null;
  const p=ctx.S.data.project;
  if(!directed(card)&&!card.risks.length&&!card.ratios.length&&!card.props.length&&!card.slots.some(r=>r.owner_of))return null;
  const decision=card.confirm?h("label",{cls:"ads-tick"},h("input",{type:"checkbox",checked:!needsDecision(m),
    onchange:e=>{m.predictionAck=e.target.checked?card.key:null;m.paintGo?.();}}),
    "I reviewed the conflict for this shot. Continue with this plan."):null;
  return h("section",{cls:"ar-card pc-card","aria-label":"Predictive continuity"},
    bold("Predictive continuity"),issues(card),ratios(card),
    interactionPlan(p,card),visualStates(card),learned(card),
    card.director?.actions.map(a=>note(a)),
    card.props.map(r=>box("pc-state",bold(r.name),note(stateLine(p,r)||r.state||"No directed state"))),
    card.slots.filter(r=>r.owner_of||r.design_of).map(r=>note(pictureNames(p,r))),decision);
}

export function forecast(ctx,initial,open,direct=false){
  const p=ctx.S.data.project;
  const stats=box("pc-stats"),list=box("pc-list"),body=box("pc-detail"),filters=box("pc-filters");
  const shell=box("pc-review",stats,box("pc-grid",box("pc-nav",filters,list),body));
  const status=h("small",{role:"status"},"Reading the shot plans…");
  let selected,shots=[],filter=null,saving=false;
  const action=btn("Open shot",{main:true,disabled:true,onclick:()=>{modal.remove();open(selected.id);}});
  const modal=ctx.dialog(direct?"Autonomous continuity director":"Predictive continuity",shell,[status,action,btn("Close",{onclick:()=>modal.remove()})]);
  const title=id=>p.shots[id].title||"Untitled shot";
  function library(id){
    modal.remove();
    ctx.S.folder=p.library[id]?.base||ctx.S.data.project.library[id]?.base||null;
    ctx.setTab("library");ctx.select("item",id);
  }
  function correction(card,task){
    const link=task.action==="link",prepare=task.action==="prepare";
    const label=prepare?"Prepare Library draft":link?"Link to "+card.id:task.action==="choose"?"Review shot":"Open Library draft";
    const hint=prepare?"Creates the state description from the approved design. Generate and approve the new picture in Library.":
      link?"Changes this shot only. Existing renders may need review.":task.action==="choose"?"Choose the version manually in the shot inspector.":
      "Make and approve this state in Library, then return to link it.";
    const submit=btn(label,{main:prepare||link,onclick:async()=>{
      if(saving)return;
      if(task.action==="choose"){modal.remove();open(card.id);return;}
      if(!prepare&&!link){library(task.target);return;}
      saving=true;submit.disabled=true;
      status.textContent=prepare?"Preparing draft…":"Checking the approved reference…";
      try{
        const result=await ctx.post("/ads/api/continuity/autonomous",{name:p.name,created:p.created,rev:p.rev,id:card.id,item:task.item,key:task.key});
        if(ctx.S.name!==p.name)return;
        const here=modal.isConnected;
        modal.remove();
        await ctx.reload();
        if(ctx.S.name!==p.name)return;
        if(here){if(prepare)library(result.item);else open(card.id);}
        ctx.toast(prepare?"State draft prepared in Library":card.id+" linked to the approved state");
      }catch(e){status.textContent=e.message;submit.disabled=false;}
      finally{saving=false;}
    }});
    return box("pc-fix",box("pc-heading",bold(task.name+" · "+task.state),submit),note(task.change),note(hint));
  }
  function show(card,scroll=false){
    selected=card;
    action.disabled=!card;
    if(!card){body.replaceChildren(note("No shots in this view."));return;}
    if(filter&&!filter(card))filter=null;
    const visible=filter?shots.filter(filter):shots;
    filters.replaceChildren(...[["All shots",null],["Review",concerns],["Director",directed]].map(([label,value])=>
      h("button",{type:"button",cls:"ads-chip","aria-pressed":String(filter===value),disabled:!!value&&!shots.some(value),
        onclick:()=>{filter=value;show(value?shots.find(value):selected,true);}},label)));
    list.replaceChildren(...visible.map(r=>h("button",{type:"button","aria-pressed":String(r===card),
      "data-risk":String(concerns(r)),onclick:()=>show(r)},bold(r.id),h("span",{},title(r.id)),note(r.blocked?"Blocked":r.confirm?"Conflict":r.risks.length?"Review":directed(r)?"Auto":""))));
    if(scroll)list.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:"nearest"});
    const sh=p.shots[card.id],rows=card.rows||[],props=card.props||[],slots=card.slots||[];
    const references=rows.map(r=>box("pc-ref",r.file?h("img",{src:ctx.media(r.file,320),alt:r.name}):note("No design"),
      box("",bold(r.name),note([r.n?"v"+r.n:"Unapproved",r.cm?r.cm+" cm":"",r.included?detail(r.detail):"Linked"].filter(Boolean).join(" · ")))));
    const changes=props.map(r=>{
      const appearances=shots.filter(s=>s.props?.some(v=>v.item===r.item));
      const chain=appearances.map(s=>{
        const state=s.props.find(v=>v.item===r.item);
        const description=stateLine(p,state)||state.state||"No state recorded";
        return h("button",{type:"button",title:description,"aria-pressed":String(s===card),onclick:()=>show(s,true)},s.id,
          note(state.entry||(state.state?"State":"—")));
      });
      return box("pc-prop",box("pc-heading",bold(r.name),note(r.source)),box("pc-summary",stateLine(p,r)),
        r.state?note(r.state):null,r.events.map(e=>note("Cut "+e.cut+" · "+owner(p,e.giver)+" ("+e.from_hand+" hand) → "+owner(p,e.receiver)+(e.to_hand?" ("+e.to_hand+" hand)":""))),
        box("pc-chain",chain));
    });
    body.replaceChildren(...[
      box("pc-heading",note("SCENE "+sh.scene+"   /   "+card.id),note(card.guide||"")),
      h("h3",{},title(card.id)),note(sh.opens||sh.cuts?.[0]?.action||""),
      ...issues(card),
      interactionPlan(p,card),visualStates(card),
      learned(card),
      ...(card.director?.variants||[]).map(t=>correction(card,t)),
      card.director?.actions.length?box("pc-fix",bold("Automatic adjustments"),card.director.actions.map(a=>note(a))):null,
      card.mode==="clip"?note("This shot starts without a new still. Review the clip inputs on its run card."):null,
      rows.length?box("pc-heading",bold("Linked designs"),note(card.source==="built"?"Studio direction":"Saved wording preserved")):null,
      references.length?box("pc-refs",references):null,
      ...ratios({ratios:card.ratios||[]}),
      slots.length?box("pc-order",bold("Planned image order"),slots.map((s,i)=>box("pc-slot",bold(String(i+1).padStart(2,"0")),pictureNames(p,s)))):null,
      ...changes,card.guidance?h("details",{},h("summary",{},"Opening guidance"),note(card.guidance)):null
    ].filter(Boolean));
    body.scrollTop=0;
    body.querySelectorAll(".pc-chain").forEach(el=>{
      const active=el.querySelector('[aria-pressed="true"]');
      if(active)el.scrollLeft=active.offsetLeft-el.clientWidth/2+active.offsetWidth/2;
    });
  }
  async function load(){
    try{
      const data=await ctx.post("/ads/api/continuity/predict",{name:p.name,created:p.created,rev:p.rev});
      if(!shell.isConnected)return;
      shots=data.shots;
      const statsFor=(v,label)=>box("pc-stat",bold(String(v)),note(label));
      stats.replaceChildren(bold(p.title||p.name),statsFor(shots.length,"Shots"),statsFor(shots.filter(concerns).length,"Review"),
        statsFor(shots.filter(directed).length,"Directed"));
      status.textContent="Default shot plans · No render started";
      if(direct&&shots.some(directed))filter=directed;
      show((direct&&(shots.find(s=>s.director?.variants.length)||shots.find(directed)))||shots.find(s=>s.id===initial)||shots.find(concerns)||shots[0],true);
    }catch(e){status.textContent=e.message;body.replaceChildren(btn("Retry",{onclick:load}));}
  }
  load();
}
