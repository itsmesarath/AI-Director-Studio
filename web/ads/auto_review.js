import {h,btn} from "./ui.js";
import {correction,repairReferences,compositionPanel,anatomyPanel,repairTarget,statePanel,creativePanel} from "./scene_review.js";
import {intelligence} from "./visual_intelligence.js";
import {spatialPanel} from "./spatial.js";
import {guidedRepair} from "./director_mark.js";

const progress={queued:"Waiting in line",waiting:"Waiting for the GPU",locating:"Finding the detail",comparing:"Checking composition & designs"};
const line=(...kids)=>h("div",{cls:"ar-line"},kids);
const note=text=>h("small",{},text);

export function reviewReady(ctx,m){
  if(m.reviewWarning&&m.reviewWarning!==m.reviewAck){
    m.paintGo?.();
    ctx.toast("Review the opening or choose to continue with this version.","info");
    ctx.S.root.querySelector(".ads-make .ar-card")?.scrollIntoView({block:"center"});
    return false;
  }
  return true;
}

export function reviewLabel(check){
  const r=check.report;
  return progress[check.state]||({accepted:"Accepted",intentional:"Intentional",repair:"Needs repair"})[r?.decision]||
    ({match:"Looks consistent",unclear:"Check manually",discrepancy:"Possible mismatch"})[r?.result]||
    (check.state==="idle"?"Not checked":check.state==="changed"?"Check again":"Manual review");
}

export function reviewCard(ctx,sh,v,clip=null){
  if(!ctx.get||!ctx.openReview||(!v&&clip))return null;
  const {S}=ctx,p=S.data.project,id=sh.id;
  const stamp={name:p.name,created:p.created,rev:p.rev,id,n:v?.n||0};
  const source=repairReferences(p,id,S.data.connections?.[id]||[]);
  const card=h("section",{cls:"ar-card","aria-label":v?"Continuity check for version "+v.n:"Automatic continuity"});
  const here=()=>card.isConnected&&S.data?.project===p;
  const prepare=r=>ctx.openReview(id,v.n,correction(r,source));
  let timer,epoch=0;
  async function load(){
    if(!here())return;
    const tick=++epoch;
    clearTimeout(timer);
    try{
      const data=await ctx.get("/ads/api/continuity/automatic?"+new URLSearchParams(stamp));
      if(!here()||tick!==epoch)return;
      if(v&&(data.sha!==v.sha256||data.n!==v.n))throw Error("Refresh the current version.");
      if(!v){card.replaceChildren(btn("Spatial intelligence",{quiet:true,onclick:spatial}),toggle(data));return;}
      paint(data);
      if(progress[data.state])timer=setTimeout(load,2200);
    }catch(e){
      if(here()&&tick===epoch)card.replaceChildren(note("Could not read the opening check."),btn("Retry",{quiet:true,onclick:load}));
    }
  }
  async function update(path,extra){
    clearTimeout(timer);epoch++;card.inert=true;
    try{
      await ctx.post("/ads/api/continuity/"+path,{...stamp,...extra});
      if(here())refreshCards(S.root);
    }catch(e){if(here()){ctx.toast(e.message,"bad");load();}}
    finally{card.inert=false;}
  }
  function inspect(focus){
    const close=()=>modal.remove();
    const modal=ctx.dialog("Visual intelligence",intelligence(ctx,p,id,v,{item:focus.item,initial:focus.box,
      repair:(report,r)=>{close();prepare({...report,subject:r.id});}}),[btn("Close",{onclick:close})]);
  }
  function toggle(data){
    return h("label",{title:"Applies to new renders and edited stills in this film"},
      h("input",{type:"checkbox",checked:data.enabled,onchange:e=>update("automatic",{enabled:e.target.checked})}),
      "Auto-check new stills in this film");
  }
  function spatial(){
    const close=()=>modal.remove();
    const content=spatialPanel(ctx,sh,v,{repair:r=>{close();prepare(r);},change:()=>refreshCards(S.root)});
    const modal=ctx.dialog("Spatial intelligence",content,[btn("Close",{onclick:close})]);
  }
  function paint(data){
    const r=data.report, pending=progress[data.state];
    const head=line(h("strong",{},"Continuity · v"+v.n),h("span",{role:"status"},data.spatial?.length?"Check spacing":reviewLabel(data)));
    card.dataset.state=pending?"checking":data.warning?"warning":"ready";
    const actions=[];
    if(!pending&&!r&&data.available)actions.push(btn(data.state==="idle"?"Check now":"Retry check",{
      quiet:true,onclick:()=>update("retry",{key:data.key})}));
    if(r?.focus)actions.push(btn("Inspect region",{quiet:true,onclick:()=>inspect(r.focus)}));
    if(r?.correction&&r.result==="discrepancy"&& !["accepted","intentional"].includes(r.decision))
      actions.push(btn("Draft repair",{main:true,onclick:()=>repairTarget(r)?guidedRepair(ctx,id,v,r,repairTarget(r)):prepare(r)}));
    if(!pending&&(r||data.problems.length||clip))actions.push(btn("Review",{quiet:true,onclick:()=>ctx.openReview(id,v.n)}));
    const nodes=[head];
    if(pending)nodes.push(note("Checking locally. You can keep working."));
    if(data.message)nodes.push(note(data.message));
    if(!data.available&&!r&&!data.message)nodes.push(note("Local vision unavailable. Review the picture manually."));
    if(r){
      const subject=p.library[r.subject]?.name;
      nodes.push(h("p",{},subject?h("b",{},subject+" · "):null,r.observation));
      if(r.correction)nodes.push(note(r.correction));
      const creative=creativePanel(r,prepare);
      if(creative)nodes.push(creative);
      const state=statePanel(r,prepare);
      if(state)nodes.push(state);
      const anatomy=anatomyPanel(r,v,ctx.media,prepare,row=>guidedRepair(ctx,id,v,r,row));
      if(anatomy)nodes.push(anatomy);
      const panel=compositionPanel(r,prepare);
      if(panel)nodes.push(panel);
    }
    if(data.problems.length)nodes.push(note(data.problems.join(" · ")));
    if(data.spatial?.length)nodes.push(note(data.spatial[0].observation));
    actions.push(btn("Spatial intelligence",{quiet:true,onclick:spatial}));
    if(actions.length)nodes.push(line(actions));
    if(clip){
      clip.reviewWarning=data.ack;
      if(clip.reviewAck!==data.ack)delete clip.reviewAck;
      if(data.warning)nodes.push(h("label",{},h("input",{type:"checkbox",checked:!!clip.reviewAck,
        onchange:e=>{clip.reviewAck=e.target.checked?data.ack:null;}}),"Continue with this opening despite the warning"));
    }else{
      nodes.push(toggle(data));
    }
    card.replaceChildren(...nodes);
  }
  card.addEventListener("review-refresh",load);
  setTimeout(load,0);
  return card;
}

export function refreshCards(root){
  for(const node of root.querySelectorAll(".ar-card"))node.dispatchEvent(new Event("review-refresh"));
}
