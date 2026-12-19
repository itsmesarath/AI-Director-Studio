import {h,btn} from "./ui.js";
import {intelligence} from "./visual_intelligence.js";
import {investigation} from "./investigate.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const row=(...kids)=>box("vi-row",kids);
const note=text=>h("small",{},text);
const bold=text=>h("strong",{},text);
const option=(value,text)=>h("option",{value},text);
const stamp=s=>s.id+" · F "+s.frame;
const jpg=s=>"data:image/jpeg;base64,"+s.image;
const kept=s=>s.takes.find(t=>t.n===s.kept);

export function comparison(samples,index,region,prior){
  const current=samples[index],selected=current.regions[region];
  const i=prior??index-1,before=samples[i];
  const match=before && selected && (i===index-1 ? before.regions[selected.previous] :
    before.regions.find(r=>r.track===selected.track));
  return {current,selected,before,match};
}

export function temporal(ctx,shots,first,jump){
  const p=ctx.S.data.project,available=shots.filter(s=>kept(s));
  const select=h("select",{"aria-label":"Kept shot"},available.map(s=>option(s.id,s.id+" · "+(s.title||"Take "+s.kept))));
  const field=h("input",{"aria-label":"Additional detail",placeholder:"Optional detail, e.g. yellow boot",maxlength:32});
  const header=row(select,field),stage=box("vi-stage"),strip=box("vi-strip"),side=box("vi-side");
  const status=h("small",{role:"status","aria-live":"polite"});
  const screen=box("vi-screen",stage,strip);
  const panel=box("vi-panel ti-panel",header,box("vi-grid",screen,side),status);
  const actions=box("ti-actions"),holder=box("ti-holder",panel);
  const modal=ctx.dialog("Temporal intelligence",holder,[actions,btn("Close",{onclick:()=>modal.remove()})]);
  let shot=first,data,index=0,region=0,prior,busy=false,stop=false,query="";
  select.value=shot.id;
  const closeAt=(s,f)=>{modal.remove();jump(s,f);};
  function inspect(sample,r){
    const s=p.shots[sample.id],ids=data.labels[r?.label]||[];
    const iid=ids.length===1?ids[0]:null;
    const linked=iid&&p.library[iid]?.approved;
    const pin=s.continuity_pins?.[iid];
    const fresh=!pin||p.library[iid]?.versions.find(v=>v.n===linked)?.sha256===pin.sha256;
    const view=intelligence(ctx,p,s.id,kept(s),{frame:sample.frame,initial:r?.box,
      item:linked&&fresh?iid:"",seek:f=>closeAt(s,f)});
    holder.replaceChildren(view);
    actions.replaceChildren(btn("Back to timeline",{onclick:()=>{holder.replaceChildren(panel);controls();}}));
  }
  function controls(){
    select.disabled=field.disabled=busy;
    const report=data?.report;
    const investigate=report&&(report.flags.length||report.marks.length)?btn("Investigate with AI",{main:true,onclick:()=>{
      const finding=report.flags.findIndex(f=>f.sample===index&&f.region===region&&f.prior===(prior??index-1));
      investigation(ctx,shot,data,data.query,Math.max(0,finding),holder,actions,modal,()=>{
        holder.replaceChildren(panel);controls();
      });
    }}):null;
    actions.replaceChildren(...(busy?[btn(stop?"Stopping…":"Stop after shot",{disabled:stop,onclick:()=>{stop=true;controls();}})]:[
      ...(investigate?[investigate]:[]),
      btn("Scan take",{main:!investigate,onclick:()=>run([shot],"scan")}),
      btn("Scan kept film",{disabled:available.length<2,onclick:()=>run(available,"scan")})]));
  }
  async function run(batch,action){
    if(busy)return;
    busy=true;stop=false;controls();panel.setAttribute("aria-busy","true");
    side.inert=screen.inert=true;
    let done=0,flags=0;
    try{
      if(query!==field.value.trim()){
        available.forEach((s,i)=>select.options[i].textContent=s.id+" · "+(s.title||"Take "+s.kept));
      }
      query=field.value.trim();
      for(const s of batch){
        if(!modal.isConnected||stop)break;
        const t=kept(s);
        status.textContent=action==="open"?"Reading saved checks…":"Scanning "+s.id+" locally · "+(done+1)+" of "+batch.length;
        const result=await ctx.post("/ads/api/continuity/temporal",{name:p.name,created:p.created,rev:p.rev,
          id:s.id,n:t.n,sha:t.sha256,query,action});
        if(!modal.isConnected)return;
        shot=s;select.value=s.id;data=result;data.query=query;done++;
        const report=data.report,count=report?.flags.length||0;
        flags+=count;
        if(report)select.selectedOptions[0].textContent=s.id+" · "+count+" visual flags · "+(s.title||"Take "+t.n);
        index=report?.samples.findIndex(x=>x.id===s.id)??0;
        region=0;prior=undefined;draw();
      }
      status.textContent=batch.length>1?(stop?"Stopped · ":"")+done+" takes checked · "+flags+" visual flags. Select a shot above.":
        data.cached?"Saved local scan · This take and trim":data.report?"Local inference · "+data.report.seconds+" s":
        "Local analysis only · No edits or approvals";
    }catch(e){status.textContent=e.message;select.value=shot.id;}
    finally{busy=false;controls();side.inert=screen.inert=false;panel.removeAttribute("aria-busy");}
  }
  select.onchange=()=>run([available.find(s=>s.id===select.value)],"open");
  field.onkeydown=e=>{if(e.key==="Enter")run([shot],"scan");};
  field.oninput=()=>{status.textContent="Scan again to include a new detail. Current review remains unchanged.";};
  function choose(i,j=0,prev){
    index=i;region=j;prior=prev;draw();
  }
  function frame(s,r,caption){
    const im=h("img",{src:jpg(s),alt:caption+" "+stamp(s)});
    const area=box("vi-area",im);
    im.onload=()=>{
      area.style.setProperty("--ratio",im.naturalWidth/im.naturalHeight);
      if(im.naturalHeight>im.naturalWidth)area.dataset.portrait="";
    };
    if(r){
      const [left,top,width,height]=r.box.map(x=>100*x+"%");
      area.append(h("span",{cls:"vi-mark",style:{left,top,width,height}}));
    }
    return box("vi-stage",area,box("vi-caption",caption+" · "+stamp(s)));
  }
  function draw(){
    const report=data.report;
    strip.hidden=!report;
    if(!report){
      const video=h("video",{src:ctx.media(kept(shot).file),controls:true,preload:"metadata",playsinline:true});
      video.muted=true;
      video.onloadedmetadata=()=>video.currentTime=(data.start+.01)/24;
      stage.replaceChildren(video);
      side.replaceChildren(bold("Review the kept trim"),note("F "+data.start+" – "+(data.end-1)+" · "+data.cuts.length+" directed cuts"),
        box("vi-score",bold("Details to follow"),note(Object.keys(data.labels).join("  ·  ")),
          note("Each scan samples up to 24 frames and checks motion on every frame.")),
        note(data.previous?"Includes the exit from "+data.previous+" for "+data.shared.join(", ")+".":"No eligible adjacent take with shared references in the same state."),
        note("Scan kept film checks each kept take in order. Closing this window stops after the current take."),
        data.missing.length?bold("Missing local models · "+data.missing.join(", ")):null);
      return;
    }
    const {samples,flags,marks}=report;
    const {current:s,selected:r,before,match}=comparison(samples,index,region,prior);
    const prev=before&&frame(before,match,"Before");
    stage.replaceChildren(box("ti-pair",prev,frame(s,r,s.cut||"Selected")));
    const buttons=samples.map((v,i)=>h("button",{type:"button","aria-pressed":String(index===i),
      "data-flag":String(flags.some(f=>f.sample===i)),title:[v.cut,stamp(v)].filter(Boolean).join(" · "),
      onclick:()=>choose(i,Math.max(0,v.regions.findIndex(a=>a.track===r?.track)))},h("img",{src:jpg(v),alt:stamp(v)}),note(v.id!==shot.id?v.id:"F "+v.frame)));
    strip.replaceChildren(...buttons);
    strip.scrollLeft=Math.max(0,buttons[index].offsetLeft-strip.clientWidth/2+buttons[index].offsetWidth/2);
    const picker=h("select",{"aria-label":"Region in this frame",onchange:e=>choose(index,Number(e.target.value))},
      s.regions.map((a,i)=>option(i,a.label+" · "+Math.round(100*a.score)+"% detector score · "+Math.round(100*(a.box[0]+a.box[2]/2))+"% from left")));
    picker.value=String(region);
    const score=r&&(prior!==undefined&&prior===r.origin&&prior!==index-1?r.baseline:r.similarity);
    const trail=r&&samples.map((v,i)=>{
      const j=v.regions.findIndex(a=>a.track===r.track);
      const height=v.regions[j]?.box[3];
      return h("button",{type:"button",disabled:j<0,"aria-pressed":String(index===i),
        title:stamp(v)+(height?" · "+Math.round(height*100)+"% of frame height":" · No match"),
        onclick:()=>choose(i,j)},h("span",{style:{height:height?Math.max(6,height*100)+"%":"2px"}}));
    });
    const summary=box("vi-score",row(bold(stamp(s)),note((s.frame/24).toFixed(2)+" s")),
      r?picker:note("No reliable region here. You can draw a box in Inspect frame."),
      r?row(note("Tracked height"),note(Math.round(r.box[3]*100)+"% of frame")):null,
      r?box("ti-trail",trail):null,
      match&&score!=null?row(note("DINOv2 similarity"),bold(score.toFixed(3))):r?note("No confident match to the displayed frame."):null,
      match&&r.dx!=null&&before===samples[index-1]?note("Travel · "+Math.round(Math.abs(r.dx)*100)+"% "+(r.dx<0?"left":"right")+", "+Math.round(Math.abs(r.dy)*100)+"% "+(r.dy<0?"up":"down")+" · Height ×"+r.scale.toFixed(2)):null,
      row(btn("Inspect frame",{onclick:()=>inspect(s,r)}),btn("Go to frame",{quiet:true,onclick:()=>closeAt(p.shots[s.id],s.frame)})));
    const evidence=flags.map(f=>h("button",{type:"button",cls:"ti-flag",
      "aria-pressed":String(index===f.sample&&region===f.region&&(prior??index-1)===f.prior),
      onclick:()=>choose(f.sample,f.region,f.prior)},bold("F "+samples[f.sample].frame),
      box("",f.reason,note(f.label+(f.reason==="Detection gap"?" · check F "+samples[f.sample-1].frame:"")))));
    const detected=samples.filter(v=>v.id===shot.id&&v.regions.length).length;
    side.replaceChildren(row(bold(flags.length+" visual flags"),note(detected+" / "+samples.filter(v=>v.id===shot.id).length+" samples with regions")),
      summary,note("Check the boxes. Similarity ranges from −1 to 1. Camera moves, pose, lighting and occlusion can change scores."),
      flags.length?box("ti-flags",evidence):note(detected?"No large changes in matched regions. Unmatched details still need review.":"No reliable regions to compare. Try a more specific detail."),
      h("details",{},h("summary",{},"Motion events · "+marks.length),marks.map(m=>btn("F "+(data.start+m.frame)+" · "+m.reason,{onclick:()=>closeAt(shot,data.start+m.frame)}))),
      note("Searched · "+Object.keys(data.labels).join(", ")));
  }
  run([first],"open");
}
