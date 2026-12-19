import {h,btn} from "./ui.js";

const row=(...kids)=>h("div",{cls:"dir-row"},kids);
const meta=text=>h("span",{cls:"t-meta"},text);
const option=(value,label)=>h("option",{value},label);
const tc=f=>[Math.floor(f/86400),Math.floor(f/1440)%60,Math.floor(f/24)%60,f%24].map(x=>String(x).padStart(2,"0")).join(":");
const levels=["","Critical","Review","Advisory"];

export function qualityView(ctx,switchTab){
  const {S,post}=ctx,{project:p,spans}=S.data;
  const exports=[...(p.cut?.exports||[])].reverse();
  if(!exports.length)return h("div",{cls:"dir-stack"},h("h3",{},"Film quality control"),
    meta("Export a film from Cut to inspect the finished picture and sound."),btn("Open Cut",{onclick:()=>ctx.setTab("cut")}));
  const status=h("div",{cls:"t-meta",role:"status"});
  const choose=h("select",{"aria-label":"Film export",onchange:()=>open()},exports.map(e=>option(e.file,e.file.split("/").pop())));
  if(exports.some(e=>e.file===S.qcFile))choose.value=S.qcFile;
  const actions=row(),summary=h("div",{cls:"qc-stats"}),list=h("div",{cls:"qc-findings"}),details=h("div",{cls:"dir-stack"});
  const player=h("video",{controls:true,playsinline:true,preload:"metadata"});
  const evidence=h("div",{cls:"dir-stack"});
  const filter=h("select",{"aria-label":"Finding filter",onchange:draw},
    option("open","Open findings"),option("all","All findings"),option("ai","AI findings"),option("done","Acknowledged"));
  const position=meta(tc(0));
  const transport=row(btn("−1 frame",{quiet:true,onclick:()=>step(-1)}),position,btn("+1 frame",{quiet:true,onclick:()=>step(1)}));
  player.ontimeupdate=()=>position.textContent=tc(Math.floor(player.currentTime*24));
  const grid=h("div",{cls:"qc-grid"},h("div",{cls:"dir-stack"},player,transport,evidence),h("div",{cls:"dir-stack"},row(h("strong",{},"Repair list"),filter),list));
  const root=h("section",{cls:"dir-stack qc"},row(h("h3",{},"Film quality control"),choose),actions,status,summary,grid,details);
  let report=null, busy=false, stop=false, selected=null;
  const here=()=>root.isConnected&&S.name===p.name;
  const at=f=>report.rows.findIndex(r=>f>=r.start&&f<r.end);
  const done=m=>report.done.includes(m.key);
  const request=async(op,extra={})=>{
    const data=await post("/ads/api/quality",{name:p.name,rev:p.rev,created:p.created,file:choose.value,op,...extra});
    report=data.report;
  };
  function jump(frame){
    player.pause();player.currentTime=(frame+.01)/24;
  }
  function step(delta){
    if(report?.frames)jump(Math.max(0,Math.min(report.frames-1,Math.floor(player.currentTime*24)+delta)));
  }
  function samples(r){
    const strip=h("div",{cls:"qc-samples"});
    if(!r?.samples.length||busy)return strip;
    const film=h("video",{muted:true,preload:"metadata",playsinline:true});
    let i=0;
    const seek=()=>{film.currentTime=(r.samples[i]+.25)/24;};
    film.onloadedmetadata=seek;
    film.onseeked=()=>{
      if(!strip.isConnected)return;
      const canvas=strip.children[i].firstChild;
      canvas.height=Math.round(canvas.width*film.videoHeight/film.videoWidth);
      canvas.getContext("2d").drawImage(film,0,0,canvas.width,canvas.height);
      if(++i<r.samples.length)seek();
      else {film.onloadedmetadata=film.onseeked=null;film.removeAttribute("src");film.load();}
    };
    for(const f of r.samples)strip.append(h("button",{type:"button",onclick:()=>jump(f)},h("canvas",{width:320,height:180}),tc(f)));
    film.src=player.src;
    return strip;
  }
  function match(i,frame){
    const target=report.rows[i];
    if(!target||target.still)return null;
    const valid=(r,f)=>r.id&&r.take&&p.shots[r.id]?.kept===r.take&&spans[r.id]?.in_f<=f&&spans[r.id]?.out_f>f;
    const b=target.offset+frame-target.start;
    if(!valid(target,b))return meta("The cut changed. Review the export before comparing current takes.");
    for(const item of target.subjects){
      const earlier=report.rows.slice(0,i).reverse().find(r=>r.id!==target.id&&r.subjects.includes(item)&&r.samples.length);
      if(!earlier)continue;
      const a=earlier.offset+earlier.samples[Math.floor(earlier.samples.length/2)]-earlier.start;
      if(!valid(earlier,a))continue;
      return btn("Match "+p.library[item].name+" · "+earlier.id+" / "+target.id,{onclick:()=>{
        S.qcPair={item,pair:[{id:earlier.id,frame:a},{id:target.id,frame:b}]};
        switchTab("Match frames");
      }});
    }
    return null;
  }
  function focus(m){
    selected=m.key;jump(m.frame);draw();
  }
  function shot(i){
    const r=report.rows[i],v=report.reviews[i],frame=v?.frame??r.start;
    selected=null;jump(frame);
    evidence.replaceChildren(row(h("strong",{},r.id||"Film"),meta(v?.category||"Awaiting AI")),
      samples(r),
      meta(v?.text||"No AI verdict yet."),meta(v?.refs?.join(" · ")||""),
      row(match(i,frame),btn(v?"Recheck shot":"Check shot",{disabled:busy,onclick:()=>run("single",i)})));
  }
  function controls(){
    choose.disabled=busy;
    actions.replaceChildren(...(busy?[btn("Stop after check",{onclick:()=>{stop=true;status.textContent="Finishing this check…";}})]:[
      btn("Scan film",{main:true,onclick:()=>run("scan")}),
      btn(report?.rows.length&&Object.keys(report.reviews).length===report.rows.length?"Rerun AI review":"AI review",{disabled:!report?.rows.length,onclick:()=>run("vision")}),
      btn("Download report",{quiet:true,disabled:!report,onclick:download}),
      meta("Full decode and technical scan · Local AI samples up to three frames per shot.")]));
  }
  function draw(){
    controls();list.replaceChildren();summary.replaceChildren();details.replaceChildren();evidence.replaceChildren();
    if(!report){list.append(meta("Scan this export to build a prioritized repair list."));return;}
    const {marks,rows,reviews,verification,audio}=report;
    const stat=(value,label)=>h("div",{},h("strong",{},String(value)),meta(label));
    const remaining=marks.filter(m=>!done(m));
    summary.append(stat(verification.ok?"Passed":"Failed","Delivery check"),
      stat(report.frames.toLocaleString(),"Frames scanned"),stat(Object.keys(reviews).length+" / "+rows.length,"AI reviews"),
      stat(audio?audio.lufs+" LUFS":"—",audio?audio.dbtp+" dBTP":"Audio"),
      stat(remaining.length,"Open findings"));
    const visible=marks.filter(m=>filter.value==="all"||(filter.value==="done"?done(m):filter.value==="ai"?m.source==="AI":!done(m)));
    if(!visible.length)list.append(meta("No findings in this view."));
    const current=visible.find(m=>m.key===selected)||visible[0];
    for(const m of visible){
      list.append(h("button",{type:"button",cls:"qc-item qc-l"+m.level,"aria-pressed":String(m===current),onclick:()=>focus(m)},
        row(h("strong",{},done(m)?"Acknowledged":levels[m.level]),meta(m.source+" · "+m.category),meta(tc(m.frame))),
        h("span",{},m.text)));
    }
    if(current){
      const m=current,i=at(m.frame),r=rows[i];
      evidence.append(row(btn(tc(m.frame),{onclick:()=>jump(m.frame)}),h("strong",{},m.category),
        meta(m.category==="Audio"||m.category==="Delivery"?"Export":r?.id||"Film")),
        h("div",{},m.text),meta(m.action),m.source==="AI"?samples(r):h("span"),row(
          btn(done(m)?"Reopen":"Acknowledge",{disabled:busy,onclick:()=>run("resolve",m)}),
          m.category==="Audio"?btn("Sound Studio",{onclick:()=>switchTab("Sound Studio")}):match(i,m.frame),
          r?.id&&p.shots[r.id]?btn("Review takes",{quiet:true,onclick:()=>ctx.review(r.id)}):null));
    }
    const uncertain=Object.values(reviews).filter(v=>v.category==="Uncertain").length;
    details.append(row(h("strong",{},"Shot evidence"),meta(uncertain+" uncertain · Select a shot to inspect samples. AI findings need human review.")),
      h("div",{cls:"qc-shots"},rows.map((r,i)=>h("button",{type:"button",cls:"qc-item",onclick:()=>shot(i)},
        h("strong",{},r.id||"Film"),meta(tc(r.start)),meta(reviews[i]?.category||"Unchecked")))),
      meta("Checked "+new Date(report.checked*1000).toLocaleString()+" · Timecode at 24 fps. Acknowledging a finding leaves the film unchanged."));
  }
  async function run(op,arg){
    if(busy)return;
    busy=true;stop=false;draw();
    try{
      if(op==="vision"){
        const missing=report.rows.map((r,i)=>i).filter(i=>!report.reviews[i]);
        const batch=missing.length?missing:report.rows.map((r,i)=>i);
        for(const i of batch){
          if(stop||!here())break;
          status.textContent="Local AI · "+(report.rows[i].id||"Film")+" · "+(i+1)+" / "+report.rows.length;
          await request("vision",{index:i});draw();
        }
      }else{
        status.textContent=({load:"Reading saved review…",scan:"Checking every frame and measuring audio…",single:"Reviewing shot…",resolve:"Saving review…"})[op];
        await request(op==="single"?"vision":op,op==="single"?{index:arg}:op==="resolve"?{key:arg.key,done:!done(arg)}:{});
      }
      status.textContent=stop?"Stopped. Completed checks are saved.":op==="load"?"":op==="resolve"?"Review saved.":"Check complete.";
    }catch(e){status.textContent=e.message;}
    finally{busy=false;draw();if(op==="single"&&report)shot(arg);}
  }
  function download(){
    const body={...report,marks:report.marks.map(m=>({...m,timecode:tc(m.frame),priority:levels[m.level],acknowledged:done(m)}))};
    const url=URL.createObjectURL(new Blob([JSON.stringify(body,null,2)],{type:"application/json"}));
    h("a",{href:url,download:"Quality-"+choose.value.split("/").pop()+".json"}).click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  function open(){
    S.qcFile=choose.value;report=null;selected=null;player.src=ctx.media(choose.value);run("load");
  }
  open();
  return root;
}
