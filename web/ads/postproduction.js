import {h,btn} from "./ui.js";

const row=(...kids)=>h("div",{cls:"dir-row"},kids);
const stack=(...kids)=>h("div",{cls:"dir-stack"},kids);
const meta=text=>h("span",{cls:"t-meta"},text);
const seconds=f=>Math.floor(f/1440)+":"+String(Math.floor(f/24)%60).padStart(2,"0")+"."+String(f%24).padStart(2,"0");
const describe=m=>m.audio?m.audio.lufs+" LUFS · "+m.audio.dbtp+" dBTP":"No measurement";

export function postProduction(ctx,switchTab){
  const {S,post}=ctx,p=S.data.project;
  const stamp={name:p.name,created:p.created,rev:p.rev};
  const source=p.cut?.exports?.at(-1);
  const title=row(h("h3",{},"Autonomous post-production"),btn("Film QC",{quiet:true,onclick:()=>switchTab("Film QC")}));
  if(p.post_source?.project&&p.post_source.project!==p.name){
    title.append(btn("Original project",{quiet:true,onclick:()=>ctx.openProject(p.post_source.project)}));
  }
  const status=h("div",{role:"status",cls:"t-meta"},"Reading finishing plan…");
  const content=stack();
  const root=h("section",{cls:"dir-stack pp"},title,status,content);
  const here=()=>root.isConnected&&S.name===p.name;
  let job={},drafts={},timer;
  const options={repairs:true,generate:false,master:true,grade:true,ai:true};
  const name=h("input",{type:"text",maxlength:64,"aria-label":"Candidate project name"});
  name.value=(p.name.slice(0,39).trim()+" - Review "+new Date().toISOString().slice(0,19).replace(/[-T:]/g,""));
  function plan(){
    if(!source)return row(meta("Export a complete cut to establish the baseline."),btn("Open Cut",{onclick:()=>ctx.setTab("cut")}));
    const choice=(key,text,desc)=>h("label",{cls:"pp-choice"},h("input",{type:"checkbox",checked:options[key],onchange:e=>options[key]=e.target.checked}),stack(h("strong",{},text),meta(desc)));
    const ready=Object.entries(drafts).map(([id,n])=>id+" · take "+n);
    const start=btn("Build candidate",{main:true,onclick:()=>{
      if(!name.value.trim()){status.textContent="Name the review project.";return;}
      if(job.state==="review"&&!confirm("Start a new comparison? This replaces the review panel. Both project copies remain on disk."))return;
      send("start",{target:name.value.trim(),...options});
    }});
    return stack(meta("Baseline · "+source.file.split("/").pop()),h("strong",{},"New project"),name,
      h("div",{cls:"pp-options"},
        choice("repairs","Use compatible repair drafts",ready.join("  /  ")||"No matching draft in this cut."),
        choice("generate","Generate new local repairs","Use Ideogram for open AI character, prop or artifact flags with a saved B crop of at least 2×. Skips shots with a draft."),
        choice("grade","Match scene color","Lightly match ungraded scenes. Keep manual looks and existing scene settings."),
        choice("master","Adjust master gain","Use measured loudness and peak headroom. Limit changes to 3 dB."),
        choice("ai","Review with local AI","Check sampled frames against references. Full technical scans always run.")),
      row(start,meta("Creates a separate project and renders a complete film. Approval is manual.")));
  }
  function display(){
    status.textContent=job.stage||"";
    if(job.state==="running"){
      content.replaceChildren(stack(row(h("strong",{},job.target),meta(job.pct+"%")),
        h("progress",{max:100,value:job.pct}),meta("You can leave this tab. The pass continues while the studio server is running."),
        btn(job.stop?"Stopping after this step…":"Stop after this step",{disabled:job.stop,onclick:()=>send("stop",{target:job.target})})));
      return;
    }
    const result=[];
    if(job.after){
      const open=btn("Open candidate project",{onclick:()=>ctx.openProject(job.target)});
      const qc=btn("Candidate QC",{onclick:async()=>{
        await ctx.openProject(job.target);
        if(S.name===job.target){S.qcFile=job.file;S.page="director";S.directorTab="Film QC";ctx.render();}
      }});
      const stat=(value,label)=>h("div",{},h("strong",{},String(value)),meta(label));
      const info=job.after,base=job.before;
      result.push(row(h("strong",{},job.target),open,qc,btn("Download comparison",{quiet:true,onclick:()=>{
        const url=URL.createObjectURL(new Blob([JSON.stringify(job,null,2)],{type:"application/json"}));
        h("a",{href:url,download:"Post-production-"+job.target+".json"}).click();
        setTimeout(()=>URL.revokeObjectURL(url),2000);
      }})),h("div",{cls:"qc-stats"},
        stat(info.delivery?"Passed":"Failed","Delivery check"),
        stat(info.frames.toLocaleString(),"Frames"),
        stat(Object.keys(job.choices).length,"Repair takes"),
        stat(info.reviews+" / "+info.shots,"AI reviews"),
        stat(info.uncertain,"Uncertain")),
        meta("Sound · "+describe(base)+" → "+describe(info)+"  /  "+(job.gain>0?"+":"")+job.gain+" dB applied"),
        meta("Scene color · "+(job.colour.length?job.colour.join(", "):"No new correction required")+" · Manual grades preserved"),
        compare(ctx,job));
      if(job.state==="review"){
        result.push(row(btn("Approve candidate",{main:true,onclick:()=>send("approve",{target:job.target,digest:job.digest})}),
          btn("Keep original",{onclick:()=>send("decline",{target:job.target,digest:job.digest})}),
          meta("Records your decision. Both films stay available and nothing is published.")));
      }
    }else if(job.target){
      result.push(meta("Project name · "+job.target+" · Use a different name for another pass."));
    }
    if(job.after)result.push(h("details",{},h("summary",{},"Build another candidate"),plan()));
    else result.push(plan());
    content.replaceChildren(...result);
  }
  async function send(op,extra={}){
    clearTimeout(timer);
    content.inert=true;
    try{
      const data=await post("/ads/api/postproduction",{...stamp,op,...extra});
      if(!here())return;
      job=data.job||{};drafts=data.drafts||drafts;
      display();
    }catch(e){status.textContent=e.message;}
    finally{
      content.inert=false;
      if(here()&&job.state==="running")timer=setTimeout(()=>{if(here())send("status");},2200);
    }
  }
  setTimeout(()=>{if(here())send("status");},0);
  return root;
}

function compare(ctx,job){
  const old=ctx.S.data.project.cut.exports.find(e=>e.file===job.original);
  const video=src=>h("video",{src,preload:"metadata",playsinline:true});
  const a=video(ctx.media(job.original)),b=video("/ads/api/media?"+new URLSearchParams({project:job.target,path:job.file}));
  a.muted=true;
  const maximum=Math.max(0,job.after.frames-1);
  const pos=meta(seconds(0));
  const bar=h("input",{type:"range",min:0,max:maximum,value:0,step:1,"aria-label":"Comparison frame",oninput:()=>jump(+bar.value)});
  const play=btn("Play both",{onclick:async()=>{
    if(!a.paused||!b.paused){pause();return;}
    if(b.ended)jump(0);
    try{await Promise.all([a.play(),b.play()]);play.firstChild.textContent="Pause";}
    catch(e){pause();ctx.toast(e.message,"bad");}
  }});
  function pause(){a.pause();b.pause();play.firstChild.textContent="Play both";}
  function jump(frame){
    pause();bar.value=frame;pos.textContent=seconds(+bar.value);
    a.currentTime=b.currentTime=(+bar.value+.01)/24;
  }
  b.onended=pause;
  b.ontimeupdate=()=>{
    bar.value=Math.floor(b.currentTime*24);pos.textContent=seconds(+bar.value);
    if(!b.isConnected){pause();return;}
    if(!b.paused&&Math.abs(a.currentTime-b.currentTime)>.08)a.currentTime=b.currentTime;
  };
  const sound=h("select",{"aria-label":"Monitor audio",onchange:()=>{a.muted=sound.value!=="a";b.muted=sound.value!=="b";}},
    h("option",{value:"b"},"Candidate sound"),h("option",{value:"a"},"Original sound"),h("option",{value:"none"},"Mute"));
  const shortcuts=row();
  let start=0;
  for(const entry of old?.edit||[]){
    const at=start;
    if(job.choices[entry.shot])shortcuts.append(btn(entry.shot+" · Take "+entry.take+" → "+job.choices[entry.shot],{onclick:()=>jump(at)}));
    start+=entry.out_f-entry.in_f;
  }
  function note(f,other){
    if(other.acknowledged.some(g=>g.key===f.key))return meta("Acknowledged in other cut");
    if(f.source!=="AI"||other!==job.after)return null;
    const sid=old?.edit?.[f.index]?.shot;
    if(!sid)return null;
    if(job.choices[sid])return meta(sid+" · Repair take applied. Compare the result.");
    if(!other.reviews)return meta(sid+" · Same take. AI check skipped.");
    return meta(sid+" · Same take. "+(other.findings.some(g=>g.index===f.index)?"Check both verdicts.":"Flag absent on rerun. No repair applied."));
  }
  const findings=(title,m,other)=>stack(row(h("strong",{},title),meta(m.findings.length+" open · "+m.acknowledged.length+" acknowledged")),
    m.findings.length?m.findings.map(f=>h("button",{type:"button",cls:"qc-item qc-l"+f.level,onclick:()=>jump(f.frame)},
      row(h("strong",{},f.category),meta(seconds(f.frame)),meta(f.source),
        note(f,other)),h("span",{},f.text),meta(f.action))):meta("No open findings."));
  const first=Object.keys(job.choices)[0];
  if(first){
    let frame=0;
    for(const entry of old?.edit||[]){
      if(entry.shot===first){
        const draft=ctx.S.data.project.shots[first]?.takes.find(t=>t.n===job.choices[first]);
        const anchor=draft?.provenance?.repair?.pair?.[1]?.frame??entry.in_f;
        const time=(frame+Math.max(0,anchor-entry.in_f)+.01)/24;
        a.currentTime=b.currentTime=time;
        bar.value=Math.floor(time*24);pos.textContent=seconds(+bar.value);
        break;
      }
      frame+=entry.out_f-entry.in_f;
    }
  }
  return stack(h("div",{cls:"fm-stage"},stack(meta("A · Original"),a),stack(meta("B · Candidate"),b)),
    row(play,sound,pos,bar),shortcuts,meta("Click a finding to jump both players. Time is shown in minutes, seconds and frames. Each export has independent acknowledgements."),
    h("div",{cls:"fm-stage"},findings("Original",job.before,job.after),findings("Candidate",job.after,job.before)));
}
