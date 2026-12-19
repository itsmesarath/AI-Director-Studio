import {h,btn} from "./ui.js";
import {planRetake} from "./retakes.js";
import {compareTakes} from "./compare.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const row=(...kids)=>box("vi-row",kids);
const note=text=>h("small",{},text);
const bold=text=>h("strong",{},text);
const option=(value,text)=>h("option",{value},text);
const verdicts={consistent:"Looks consistent",uncertain:"Check manually",defect:"Possible mismatch",
  improved:"Looks improved",unresolved:"Issue may remain"};

export function signals(data){
  const {samples,flags,marks}=data.report;
  return [...flags.map(f=>{
    const current=samples[f.reason==="Detection gap"?f.sample-1:f.sample],before=samples[f.prior];
    return {reason:f.reason,label:f.label,frame:current.frame,source:before.id,before:before.frame,
      items:data.labels[f.label]||[]};
  }),...marks.map(m=>({reason:m.reason,label:"motion",frame:data.start+m.frame,
    before:Math.max(data.start,data.start+m.frame-1),items:[]}))];
}

export function investigation(ctx,shot,data,query,first,holder,actions,modal,back){
  const p=ctx.S.data.project,take=s=>s.takes.find(t=>t.n===s.kept),t=take(shot);
  const items=signals(data),reports=data.opinions??=new Map(),assignments=data.assignments??=new Map();
  const alternatives=shot.takes.filter(v=>v.file&&v.n!==t.n).reverse();
  const select=h("select",{"aria-label":"Continuity finding",onchange:()=>choose(+select.value)});
  const status=h("small",{role:"status","aria-live":"polite"});
  const stage=box("vi-stage"),side=box("vi-side"),head=row(bold(shot.id+"  /  Take "+t.n),select);
  const panel=box("vi-panel ti-panel ir-panel",head,box("vi-grid",box("vi-screen",stage),side),status);
  holder.replaceChildren(panel);
  let index=first,candidate,busy=false,stop=false;
  const usable=i=>items[i].items.filter(id=>p.library[id]?.approved);
  const assigned=i=>assignments.get(i)||(items[i].items.length===1?usable(i)[0]:undefined);
  const needsChoice=i=>items[i].items.length>1&&!assigned(i);
  const token=(i,c)=>[i,assigned(i)||"",c?.n||""].join("/");
  const spec=i=>({name:p.name,created:p.created,rev:p.rev,id:shot.id,n:t.n,sha:t.sha256,
    query,scan:data.report.key,index:i,item:assigned(i)});
  const report=(i,c)=>reports.get(token(i,c));
  function choose(i){
    index=i;candidate=null;status.textContent="";draw();
  }
  function frame(v,f,caption){
    const player=h("video",{src:ctx.media(v.file),preload:"auto",playsinline:true});
    player.muted=true;
    player.onloadedmetadata=()=>{
      player.closest(".vi-stage")?.toggleAttribute("data-portrait",player.videoHeight>player.videoWidth);
      player.currentTime=(f+.01)/24;
    };
    player.onerror=()=>{status.textContent="Video preview unavailable. Check this take in Review.";};
    return box("vi-stage",player,box("vi-caption",caption+" · F "+f));
  }
  function controls(){
    select.disabled=busy;
    side.inert=busy;
    if(busy)panel.setAttribute("aria-busy","true");else panel.removeAttribute("aria-busy");
    actions.replaceChildren(...(busy?[btn(stop?"Stopping…":"Stop after check",{disabled:stop,onclick:()=>{stop=true;controls();}})]:[
      btn("Back to timeline",{quiet:true,onclick:back}),
      btn("Investigate all",{disabled:items.length<2||!items.some((_,i)=>!needsChoice(i)),
        onclick:()=>run(items.map((_,i)=>i).filter(i=>!needsChoice(i)))})]));
  }
  async function run(indices,alt){
    if(busy)return;
    busy=true;stop=false;controls();
    let done=0;
    try{
      for(const i of indices){
        if(!panel.isConnected||stop)break;
        index=i;candidate=alt;draw();
        status.textContent=(alt?"Checking alternative":"Investigating")+" · "+(done+1)+" of "+indices.length+" · Local vision";
        const result=await ctx.post("/ads/api/continuity/investigate",{...spec(i),candidate:alt?.n,candidate_sha:alt?.sha256});
        reports.set(token(i,alt),result);done++;
        if(!panel.isConnected)return;
        draw();
      }
      const skipped=items.filter((_,i)=>needsChoice(i)).length;
      status.textContent=(stop?"Stopped · ":"")+done+" checked · "+(skipped?skipped+" need a design selection":"Originals unchanged");
    }catch(e){status.textContent=e.message;}
    finally{busy=false;controls();}
  }
  function patch(data){
    ctx.S.temporalRepair={...data.plan,temporal:{...spec(index),key:data.key}};
    modal.remove();
    ctx.S.directorTab="Repair";ctx.renderWork();
    ctx.S.root.querySelector(".ads-work").scrollTop=0;
  }
  function draw(){
    const c=items[index],base=report(index),check=report(index,candidate);
    const card=check?.opinion;
    const source=c.source?p.shots[c.source]:shot;
    const title=(v,i)=>"F "+v.frame+" · "+v.label+" · "+v.reason+
      (report(i)?" · "+verdicts[report(i).opinion.verdict]:"");
    select.replaceChildren(...items.map((v,i)=>option(i,title(v,i))));
    select.value=String(index);
    const comparing=candidate&&check;
    stage.replaceChildren(box("ti-pair",
      comparing?frame(t,c.frame,"Original · Take "+t.n):frame(take(source),c.before,"Earlier · "+source.id),
      comparing?frame(candidate,check.candidate_frame,"Candidate · Take "+candidate.n):frame(t,c.frame,"Flagged · "+shot.id)));
    const ref=assigned(index);
    const picker=h("select",{"aria-label":"Subject to investigate",onchange:e=>{
      assignments.set(index,e.target.value);choose(index);
    }},option("","Choose who owns the detail"),usable(index).map(id=>option(id,p.library[id].name)));
    picker.value=ref||"";
    const design=p.library[ref],version=design?.versions.find(v=>v.n===design.approved);
    const refs=version?box("ir-design",h("img",{src:ctx.media(version.file,240),alt:design.name}),
      box("",note("Approved design · v"+version.n),bold(design.name),
        note(c.label+" · "+c.reason))):note("No linked design · Check the visible evidence");
    const unsure=card?.verdict==="uncertain";
    const result=card?box("vi-score",row(bold(verdicts[card.verdict]),note(unsure?"Inconclusive":card.cause)),
      unsure?box("ir-copy",c.reason==="Detection gap"?"A missed detection can be an occlusion. Check the surrounding frames.":"There is not enough evidence to recommend an edit.",
        h("details",{},h("summary",{},"Unverified model observation"),note(card.evidence))):box("ir-copy",card.evidence),
      card.correction?box("ir-copy",bold("Suggested correction"),h("div",{},card.correction)):null,
      note(check.model+" · Verify the selected frames before making a change.")):null;
    const candidatePicker=h("select",{"aria-label":"Candidate take",disabled:!!comparing},alternatives.map(v=>option(v.n,
      "Take "+v.n+" · "+(v.provenance?.engine==="ideogram_repair"?"Tracked repair":v.status||"Alternate"))));
    if(candidate)candidatePicker.value=String(candidate.n);
    const compare=alternatives.length?box("vi-score",bold("Check another take"),candidatePicker,
      comparing?null:btn("Compare with AI",{disabled:needsChoice(index),onclick:()=>run([index],alternatives.find(v=>v.n===+candidatePicker.value))}),
      comparing?row(btn("Play both",{onclick:()=>{
        modal.remove();compareTakes(ctx,shot,t,candidate,{a:c.frame,b:check.candidate_frame});
      }}),btn("Return to finding",{quiet:true,onclick:()=>choose(index)})):null,
      note("Compare corresponding frames. The action may occur at a different time.")):null;
    side.replaceChildren(...[row(bold("Continuity repair"),note((index+1)+" / "+items.length)),
      c.items.length>1?picker:null,refs,needsChoice(index)?note("Confirm the design before investigating. Batch review skips unassigned subjects."):null,
      !check?note(c.reason==="Detection gap"?"The tracker lost a detail. Check whether it was obscured.":"Check the frames and planned state with local vision. A flag alone does not establish a defect."):null,
      !check?btn("Investigate with AI",{main:true,disabled:needsChoice(index),onclick:()=>run([index])}):null,
      result, !comparing&&base?.plan?btn("Review tracked repair",{main:true,onclick:()=>patch(base)}):null,
      !comparing&&base?.opinion.verdict==="defect"?btn("Draft retake",{main:!base.plan,onclick:()=>{
        modal.remove();
        planRetake(ctx,shot,"Temporal · F "+c.frame,
          c.label+" · "+c.reason+" at frame "+c.frame+". "+base.opinion.evidence,base.opinion.correction);
      }}):null,
      !comparing&&unsure?btn("Plan manual retake",{quiet:true,onclick:()=>{
        modal.remove();
        planRetake(ctx,shot,"Manual review · F "+c.frame,"","");
      }}):null,compare,
      row(btn("Previous",{disabled:index===0,onclick:()=>choose(index-1)}),btn("Next finding",{disabled:index===items.length-1,onclick:()=>choose(index+1)}))].filter(Boolean));
    side.scrollTop=0;
    controls();
  }
  draw();
  if(!needsChoice(first))run([first]);
}

