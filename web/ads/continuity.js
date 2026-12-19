import { h, btn } from "./ui.js";
import { visualMemory } from "./cast.js";
import { intelligence } from "./visual_intelligence.js";
import { temporal } from "./temporal.js";

const meta = t => h("span",{cls:"t-meta"},t);
const row = (...kids) => h("div",{cls:"dir-row"},kids);
const stack = (...kids) => h("div",{cls:"dir-stack"},kids);
const option = (value,label) => h("option",{value},label);
const time = f => (f/24).toFixed(2)+" s";

export function continuityView(ctx, shots) {
  if (!shots.length) return meta("Add shots to the Board first.");
  const {S,get,post}=ctx, p=S.data.project, lib=p.library;
  const stamp={name:p.name,created:p.created,rev:p.rev};
  const ref = i => lib[i]?.versions.find(v=>v.n===lib[i].approved);
  const items = Object.keys(lib).filter(i=>["person","place","object"].includes(lib[i].kind) && !lib[i].turnaround);
  const appearances = i => shots.filter(s=>s.uses.some(u=>u.item===i) || s.continuity_pins?.[i]);
  const choices = ids => ids.map(i=>option(i,lib[i].name+" · "+lib[i].kind));
  let shot=shots.find(s=>s.id===S.continuityShot)||shots[0], reports={}, running=false, stop=false;
  const status=h("span",{cls:"t-meta",role:"status"},"Loading checks…");
  const list=stack(), detail=stack(), findings=stack(), actions=row();
  const filter=h("select",{"aria-label":"Filter by reference",onchange:()=> {
    const matches=visible();
    if(!matches.includes(shot)) select(matches[0]);
    else drawList();
  }},option("","All shots"),choices(items.filter(i=>appearances(i).length)));
  const visible=()=>filter.value?appearances(filter.value):shots;
  const root=h("section",{cls:"dir-stack consistency"},
    row(h("h3",{},"Continuity"),status),actions,
    h("div",{cls:"cc-grid"},stack(filter,list),detail));
  const here=()=>root.isConnected && S.name===p.name;
  const drafts=new Map();
  let player;
  function drawList(){
    list.className="cc-list";
    list.replaceChildren(...visible().map(s=>{
      const r=reports[s.id], state=s.continuity_pins?.[filter.value]?.state;
      const label=!s.kept?"No take":!r?"Unchecked":r.reviewed?"Reviewed":r.marks.length?r.marks.length+" motion flag"+(r.marks.length===1?"":"s"):"Scanned";
      return h("button",{type:"button","aria-pressed":String(shot===s),onclick:()=>select(s)},
        row(h("strong",{},s.id),meta(label)),state?meta(state):null,
        r?.vision?meta("Vision · "+r.vision.category):null);
    }));
  }
  function controls(){
    actions.replaceChildren(...(running?[btn("Stop after shot",{onclick:()=>{stop=true;}})]:[
      btn("Scan motion",{main:true,disabled:!shot.kept,onclick:()=>scan([shot])}),
      btn("Scan film",{disabled:!shots.some(s=>s.kept),onclick:()=>scan(shots.filter(s=>s.kept))}),
      btn("Compare with AI",{disabled:!shot.kept,onclick:()=>scan([shot],true)}),
      meta("Scans check every trimmed frame. Local AI compares up to five samples with up to three references.")]));
  }
  async function scan(batch,visual=false){
    running=true; stop=false; controls();
    let done=0;
    try {
      for(const s of batch){
        if(!here()||stop) break;
        status.textContent=(visual?"Comparing ":"Scanning ")+s.id+" · "+(done+1)+" / "+batch.length;
        const {report}=await post("/ads/api/continuity/scan",{...stamp,id:s.id,visual,refresh:visual});
        reports[s.id]=report; done++; drawList();
        if(s===shot) show();
      }
      status.textContent=(stop?"Stopped · ":"Checked ")+done+" / "+batch.length;
    } catch(e){status.textContent=e.message;}
    finally {running=false; controls();}
  }
  function seek(frame){
    player.pause(); player.currentTime=(reports[shot.id].start+frame+.01)/24;
  }
  function show(){
    const r=reports[shot.id];
    findings.replaceChildren();
    if(!r||!player) return;
    const url="/ads/api/shot/take_strip?"+new URLSearchParams({name:p.name,file:r.strip});
    const strip=h("div",{cls:"cc-strip"},r.frames.map((f,i)=>h("button",{type:"button",onclick:()=>seek(f)},
      h("span",{style:{backgroundImage:"url("+url+")",backgroundSize:(100*r.frames.length)+"% 100%",
        backgroundPosition:(100*i/Math.max(1,r.frames.length-1))+"% 0"}}),time(f))));
    const graph=h("canvas",{width:r.motion.length,height:48,"aria-label":"Motion intensity across the trim"});
    const g=graph.getContext("2d"), max=Math.max(2,...r.motion);
    g.fillStyle="#77c7bc";
    r.motion.forEach((v,i)=>g.fillRect(i,48,1,-Math.max(1,46*v/max)));
    g.fillStyle="#ffba69";
    r.marks.forEach(m=>g.fillRect(m.frame,0,1,48));
    findings.append(strip,graph,r.marks.length?row(r.marks.map(m=>btn(time(m.frame)+" · "+m.reason,{onclick:()=>seek(m.frame)}))):meta("No abrupt motion or long holds detected."));
    findings.append(meta([r.transition,...r.refs.filter(x=>x.previous).map(x=>x.name+" ← "+x.previous)].filter(Boolean).join("  ·  ")));
    for(const beat of r.beats||[]) findings.append(row(btn("Before "+beat.cut,{onclick:()=>seek(beat.frame-1)}),
      btn("Cut "+beat.cut+" · "+time(beat.frame),{onclick:()=>seek(beat.frame)}),meta(beat.action)));
    const v=r.vision;
    const id=shot.id;
    findings.append(row(btn(r.reviewed?"Reopen review":"Mark reviewed",{onclick:async e=>{
      e.currentTarget.disabled=true;
      try{
        const {report}=await post("/ads/api/continuity/scan",{...stamp,id,reviewed:!r.reviewed,evidence:v});
        reports[id]=report;drawList();
      }catch(err){status.textContent=err.message;}
      finally{if(shot.id===id)show();}
    }}),meta("Review applies to this trim and comparison. AI findings can be wrong.")));
    if(v) findings.append(h("div",{cls:"dir-stack cc-card"},
      row(h("strong",{},"AI review · "+v.category),btn(time(v.frame),{onclick:()=>seek(v.frame)})),
      meta(v.references.join(" · ")),v.expected?meta("Expected · "+v.expected):null,h("div",{},v.observation),
      v.category==="uncertain"?meta("Check the surrounding frames before deciding on a retake."):v.category==="clear"?null:meta(v.direction),
      v.direction && !["clear","uncertain"].includes(v.category)?btn("Use as motion draft",{onclick:()=>{
        const box=detail.querySelector(".cc-motion");
        box.value=v.direction;box.dispatchEvent(new Event("input"));box.focus();
      }}):null));
  }
  function select(s){
    shot=s; S.continuityShot=s.id;
    drawList(); controls();
    const t=s.takes.find(t=>t.n===s.kept);
    player=t?h("video",{src:ctx.media(t.file),controls:true,preload:"metadata",playsinline:true}):null;
    if(player) player.muted=true;
    const draft=drafts.get(s.id)||{motion:s.motion_direction||"",pins:structuredClone(s.continuity_pins||{})};
    drafts.set(s.id,draft);
    const pins=stack(), motion=h("textarea",{cls:"cc-motion",rows:2,maxlength:400,"aria-label":"Motion direction",
      placeholder:"Direction of travel, hand positions, camera movement…",oninput:e=>draft.motion=e.target.value});
    motion.value=draft.motion;
    function drawPins(){
      const picker=h("select",{"aria-label":"Add reference"},option("","Choose approved reference…"),
        choices(items.filter(i=>ref(i)&&!draft.pins[i])));
      const ids=[...new Set([...Object.keys(draft.pins),...s.uses.map(u=>u.item).filter(i=>items.includes(i)&&ref(i))])];
      pins.replaceChildren(row(picker,btn("Add reference",{disabled:Object.keys(draft.pins).length>=6,onclick:()=>{
        const i=picker.value;
        if(i){ draft.pins[i]={sha256:ref(i).sha256,state:""};drawPins(); }
      }})),...ids.map(i=>{
        const pin=draft.pins[i], v=ref(i), changed=pin&&pin.sha256!==v?.sha256;
        const box=h("textarea",{rows:2,maxlength:240,"aria-label":"Expected state of "+i,
          placeholder:"Expected state, e.g. lamp off, glass intact, brass frame fixed in place",
          oninput:e=>pin.state=e.target.value});
        box.value=pin?.state||"";
        return h("div",{cls:"cc-card dir-stack"},
          row(v?h("img",{src:ctx.media(v.file,256),alt:lib[i].name}):null,
            h("strong",{},lib[i]?.name||i),meta(v?"v"+v.n:"Approval missing"),
            pin?btn("Unpin",{quiet:true,onclick:()=>{delete draft.pins[i];drawPins();}}):
              btn("Set state",{disabled:Object.keys(draft.pins).length>=6,onclick:()=>{draft.pins[i]={sha256:v.sha256,state:""};drawPins();}})),
          changed?row(meta("Approval changed. Check this state again."),v?btn("Link current version",{onclick:()=>{pin.sha256=v.sha256;drawPins();}}):null):null,
          pin?box:null,
          v?h("details",{},h("summary",{},"Shared appearance"),visualMemory(ctx,i,lib[i],v,appearances(i).map(sh=>({sh})))):null);
      }));
    }
    drawPins();
    const reply=meta("");
    const save=btn("Save direction",{main:true,onclick:async()=>{
      save.disabled=true;
      try{
        await post("/ads/api/continuity/direct",{...stamp,id:s.id,...draft});
        if(here()) await ctx.reload();
      }catch(e){reply.textContent=e.message;}
      finally{save.disabled=false;}
    }});
    function inspectFrame(){
      player.pause();
      const close=()=>modal.remove();
      const content=intelligence(ctx,p,s.id,t,{frame:Math.floor(player.currentTime*24),
        seek:f=>{player.currentTime=(f+.01)/24;close();}});
      const modal=ctx.dialog("Visual intelligence",content,[btn("Close",{onclick:close})]);
    }
    detail.replaceChildren(row(h("strong",{},s.id),meta(t?"Kept take "+t.n:"No kept take"),
      t?btn("Temporal intelligence",{disabled:running,onclick:()=>{
        if(running)return;
        player.pause();
        temporal(ctx,shots,s,(target,f)=>{
          if(!visible().includes(target))filter.value="";
          if(target!==shot)select(target);
          player.pause();player.currentTime=(f+.01)/24;
        });
      }}):null,
      t?btn("Visual intelligence",{disabled:running,onclick:inspectFrame}):null,
      t?btn("Review takes",{quiet:true,onclick:()=>ctx.review(s.id)}):null),
      player||meta("You can direct this shot before rendering."),findings,
      h("strong",{},"Shot direction"),meta("Save each shot before leaving. Changes guide future renders and reviews. Existing media stays intact."),
      pins,h("strong",{},"Motion direction"),motion,row(save,reply));
    show();
  }
  setTimeout(async()=>{
    if(!here()) return;
    try {
      const data=await get("/ads/api/continuity?name="+encodeURIComponent(p.name));
      if(data.rev!==p.rev||data.created!==p.created) throw Error("Project changed. Reload to review.");
      reports=data.reports;
      status.textContent=Object.keys(reports).length+" of "+shots.length+" scanned";
    }catch(e){status.textContent=e.message;}
    if(here()) select(shot);
  },0);
  return root;
}
