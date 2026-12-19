import {h,btn} from "./ui.js";
import {intelligence} from "./visual_intelligence.js";
import {spatialPanel} from "./spatial.js";
import {guidedRepair} from "./director_mark.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const row=(...kids)=>box("sq-row",kids);
const small=text=>h("small",{},text);
const title=text=>h("strong",{},text);
const pct=x=>(100*x)+"%";
const option=(value,text,current)=>h("option",{value,selected:value===current},text);
const accepted=r=>["accepted","intentional"].includes(r.report?.decision);
const stamp=(name,p)=>({name,rev:p.rev,created:p.created});

export function reviewQueue(ids,shots){
  return ids.filter(id=>shots[id]?.ready && accepted(shots[id]));
}
export function repairReferences(p,id,links){
  const refs=[...links];
  for(const [key,pin] of Object.entries(p.shots[id].continuity_pins||{})){
    const item=p.library[key], v=item?.versions.find(v=>v.n===item.approved&&v.sha256===pin.sha256);
    if(!v)continue;
    const i=refs.findIndex(r=>r.id===key);
    if(i<0)refs.push({id:key,n:v.n,name:item.name,file:v.file,state:pin.state,crop:"",pin:true});
    else refs[i]={...refs[i],state:pin.state};
  }
  return refs;
}
export function correction(report,links){
  if(report.category==="creative"){
    return {refs:[],detail:false,text:report.correction||""};
  }
  const r=links.find(x=>x.id===report.subject && x.file);
  if(report.state_field||report.field&&report.category==="opening state"){
    return {refs:r?[r.id]:[],detail:!!r?.crop,text:[report.correction,
      r?"Use image 2 only for construction and materials. Keep the requested state in image 1.":""
    ].filter(Boolean).join(" ")};
  }
  if(report.category==="composition"){
    const ref=r&&(report.axis==="background"||report.axis==="prop")?r:null;
    const purpose=report.axis==="background"?"fixed features and materials only. Keep the shot's viewpoint":"design and materials only. Follow the intended grip and state";
    return {refs:ref?[ref.id]:[],detail:false,text:[
      "Edit only the "+report.region.toLowerCase()+" in image 1.",
      report.correction.replace(/\bimage\s+([2-9])\b/gi,ref?"image 2":"the scene"),
      ref?"Use image 2 for "+ref.name+" "+purpose+".":"",
      "Keep all unrelated details, identities, costumes and the visual style unchanged."
    ].filter(Boolean).join(" ").slice(0,1600)};
  }
  const region=(report.region||"").replaceAll("_"," ").trim();
  const target=region&&!/^image\s*1$|^frame$|^unknown$/i.test(region)?"Limit the edit to the "+region+".":"";
  const sentence=t=>t?t.trim().replace(/[.\s]+$/,"")+".":"";
  const ref=r?"Use image 2 for the approved "+r.name+(r.crop?" "+r.crop.replaceAll("_"," "):"")+" design.":"";
  return {refs:r?[r.id]:[],detail:!!r?.crop,text:[target,sentence(report.correction)||(!r?"Check the indicated area against the planned opening.":""),ref,
    r?.state?"Keep the planned state of "+r.name+" as "+sentence(r.state):"",
    "Preserve all other details, the camera, lighting and composition."].filter(Boolean).join(" ").slice(0,1600)};
}

export const repairTarget=report=>report?.anatomy?.find(r=>r.label===report.region&&r.result!=="match"&&r.points?.length&&r.prompt);

export function anatomyPanel(report,version,media,prepare,repair){
  if(!report?.anatomy?.length)return null;
  const rows=report.anatomy;
  const rank={discrepancy:0,unclear:1,match:2};
  const verdict={match:"Looks consistent",unclear:"Check manually",discrepancy:"Possible mismatch"};
  const pending=rows.filter(r=>r.result!=="match").length;
  function detail(r){
    if(!media||!version?.file||!r.box||!["join","grip","accessory"].includes(r.axis))return null;
    const [x,y,right,bottom]=r.box,w=right-x,hgt=bottom-y;
    if(!(w>0&&hgt>0))return null;
    return h("figure",{cls:"anatomy-crop",style:{aspectRatio:String(w*(version.width||1)/(hgt*(version.height||1)))}},
      h("img",{src:media(version.file),alt:r.label+" · planned area in the rendered still",loading:"lazy",
        style:{left:-100*x/w+"%",top:-100*y/hgt+"%",width:100/w+"%",height:100/hgt+"%"}}));
  }
  return h("details",{cls:"ads-composition anatomy-checks"},
    h("summary",{},"Anatomy · "+(pending?pending+" to review":rows.length+" checks passed")),
    [...rows].sort((a,b)=>rank[a.result]-rank[b.result]).map(r=>h("div",{cls:"ac-check","data-result":r.result},
      h("div",{},title(r.label),small(verdict[r.result])),
      detail(r),h("p",{},r.observation),
      r.checks?.digits?small("Digits · "+({occluded:"partly hidden",five:"five visible"}[r.checks.digits]||r.checks.digits)):null,
      r.result!=="match"?small("Planned · "+r.expected):null,
      repair&&r.result!=="match"&&r.points?.length&&r.prompt?btn("Repair this area",{onclick:()=>repair(r)}):
      r.correction&&prepare?btn("Prepare edit",{quiet:true,onclick:()=>prepare({category:"contact",
        subject:"frame",region:r.label,correction:r.correction})}):null)));
}

export function statePanel(report,prepare){
  if(!report?.state_checks?.length)return null;
  const rows=report.state_checks;
  const count=rows.filter(r=>r.result!=="match").length;
  const label={match:"Consistent",unclear:"Check manually",discrepancy:"Possible mismatch"};
  const resolved=["intentional","accepted"].includes(report.decision);
  return h("details",{cls:"ads-composition state-checks",open:!!count&&!resolved},
    h("summary",{},"Visual state · "+(count?count+" to review":rows.length+" consistent")),
    rows.map(r=>h("div",{cls:"ac-check","data-result":r.result},
      h("div",{},title(r.name),small(label[r.result])),
      small("Expected · "+r.expected+" · "+r.origin+" "+r.phase+" · "+r.source),
      h("p",{},r.observation),r.reason?small(r.reason):null,
      r.comparison?h("details",{},h("summary",{},"Opening comparison"),small(r.comparison)):null,
      !resolved&&r.result==="discrepancy"&&r.correction&&prepare?
        btn("Prepare state repair",{quiet:true,onclick:()=>prepare(r)}):null)));
}

export function creativePanel(report,prepare){
  const look=report?.creative;
  if(!look?.rows?.length)return null;
  const resolved=["intentional","accepted"].includes(report.decision);
  const labels={match:"Matches",unclear:"Check manually",discrepancy:"Possible mismatch"};
  const issues=look.rows.filter(r=>r.result!=="match");
  function tones(name,colors){
    if(!colors?.length||!colors.every(c=>/^#[0-9a-f]{6}$/i.test(c)))return null;
    return box("creative-tones",small(name),colors.map(c=>h("span",{title:c,style:{backgroundColor:c},"aria-label":c})));
  }
  return h("details",{cls:"ads-composition creative-checks",open:!!issues.length&&!resolved},
    h("summary",{},"Creative supervision · "+(resolved?"Reviewed":issues.length?issues.length+" to review":"All checks match")),
    title(look.name),
    tones("Directed",look.rows.find(r=>r.axis==="palette")?.expected?.match(/#[0-9a-f]{6}/gi)?.slice(0,3)),
    tones("Frame",look.swatches),
    look.swatches?small("Dark, middle and light tones. Frame samples include clothing and skin."):null,
    [...issues,...look.rows.filter(r=>r.result==="match")].map(r=>
      h("div",{cls:"ac-check","data-result":r.result},
        h("div",{},title(r.label),small(labels[r.result])),
        h("p",{},r.observation),small("Directed · "+r.expected),
        !resolved&&prepare&&r.correction?btn("Prepare "+r.label.toLowerCase()+" edit",{quiet:true,onclick:()=>prepare({
          category:"creative",subject:"frame",axis:r.axis,region:r.label,correction:r.correction})}):null)));
}

export function compositionPanel(report,prepare){
  if(!report?.composition?.length)return null;
  const rows=report.composition;
  const pending=rows.filter(r=>r.result!=="match").length;
  const label={match:"Matches",unclear:"Check manually",discrepancy:"Possible mismatch"};
  const rank={discrepancy:0,unclear:1,match:2};
  return h("details",{cls:"ads-composition"},
    h("summary",{},"Composition · "+(pending?pending+" to review":rows.length+" checks passed")),
    report.detail_review?small("Detail check · "+report.detail_review.observation):null,
    [...rows].sort((a,b)=>rank[a.result]-rank[b.result]).map(r=>{
      const m=r.measurement;
      return h("div",{cls:"ac-check","data-result":r.result},
        h("div",{},title(r.label),small(label[r.result])),
        h("p",{},r.observation),
        r.portrait&&!r.observation.includes(r.portrait.label)?small(r.portrait.label):null,
        m?small(m.slots+" · "+Math.round(100*m.observed)+"% measured · "+Math.round(100*m.target)+"% planned"):null,
        h("details",{},h("summary",{},"Direction & evidence"),small("Planned · "+r.expected),small("Still alone · "+r.independent)),
        r.correction?small(r.correction):null,
        prepare&&r.correction&&!(report.precision_reframe&&r.axis==="camera")?btn("Prepare edit",{quiet:true,onclick:()=>prepare({category:"composition",axis:r.axis,
          subject:r.reference||"frame",region:r.label,correction:r.correction})}):null);
    }));
}

export function sceneReview(ctx,go){
  const {S,get,post,media}=ctx, name=S.name;
  if(S.root.querySelector(".ads-dialog-bg")) return;
  S.desk.playing=false;
  let p=S.data.project, id=S.desk.id, version=S.desk.version, panel, ref="", overlay=false, busy=false, stop=false;
  const status=h("small",{role:"status","aria-live":"polite"},"Reading the sequence…");
  const content=box("sq-body"), root=box("sq-review",content,status);
  const close=()=>{stop=true;modal.remove();};
  const modal=ctx.dialog("Scene continuity",root,[btn("Close",{onclick:close})]);
  const here=()=>modal.isConnected && S.name===name;
  const active=()=>p.scenes.find(sc=>sc.shots.includes(id));
  const open=(idea)=>{close();go(id,idea,panel.shots[id].n);};
  async function run(fn){
    if(busy) return;
    busy=true;status.textContent="";content.inert=true;
    try{await fn();}
    catch(e){status.textContent=e.message;}
    finally{busy=false;content.inert=false;}
  }
  async function load(){
    p=S.data.project;
    const ids=p.scenes.flatMap(sc=>sc.shots).filter(i=>p.shots[i]);
    if(!ids.includes(id)) {id=ids[0];version=null;}
    const q=new URLSearchParams({name,...(version?{id,n:version}:{})});
    const result=await get("/ads/api/continuity/stills?"+q);
    if(!here()) return;
    if(result.created!==p.created||result.rev!==p.rev) throw Error("The film changed. Refresh the project and reopen this review.");
    panel=result;
    draw();
    status.textContent="Local review  ·  "+panel.model+"  ·  Decisions apply to this version only.";
  }
  const save=data=>run(async()=>{
    await post("/ads/api/continuity/sequence",{...stamp(name,p),id,...data});
    await ctx.reload();
    if(here()) await load();
  });
  const check=(ids,options={})=>run(async()=>{
    stop=false;
    const cancel=btn("Stop after this shot",{onclick:()=>{stop=true;cancel.disabled=true;}});
    root.append(cancel);
    try{
      for(const [index,key] of ids.entries()){
        if(stop||!here()) break;
        const r=panel.shots[key];
        status.textContent=key+"   ·   "+(index+1)+" of "+ids.length+"   ·   Comparing locally…";
        const data=await post("/ads/api/continuity/still_check",{...stamp(name,p),id:key,n:r.n,key:r.key,model:panel.model,...options});
        r.report=data.report;
        for(const node of S.root.querySelectorAll(".ar-card"))node.dispatchEvent(new Event("review-refresh"));
        if(here()) draw();
      }
      status.textContent=stop?"Stopped after the last check.":"Saved locally. Review decisions leave approvals unchanged.";
    }finally{cancel.remove();}
  });
  function queue(ids){
    const choices=ids.map(i=>h("input",{type:"checkbox",checked:true,value:i}));
    const start=()=>run(async()=>{
      const shots=choices.filter(c=>c.checked).map(c=>c.value);
      if(!shots.length) throw Error("Choose at least one shot.");
      const data=await post("/ads/api/production/start",{...stamp(name,p),mode:"reviewed",shots,confirm:"START_REVIEWED"});
      if(S.name===name){S.data.production=data.job;ctx.watchRuns();ctx.toast("Scene drafts queued. Track progress in Production.","info");}
      close();
    });
    content.replaceChildren(box("sq-confirm",title("Review the render queue"),
      h("p",{},"One pi-H3 1080p draft per selected opening. Stops for technical warnings. Review each take before keeping it."),
      ids.map((key,i)=>h("label",{},choices[i],key+"  ·  "+p.shots[key].title+"  ·  "+p.shots[key].length_s+" s")),
      row(btn("Back",{onclick:draw}),btn("Render selected drafts",{main:true,onclick:start}))));
  }
  function crop(r,sha){
    const photo=h("img",{src:media(r.file,1024),alt:r.name,draggable:"false"});
    const mark=box("sq-mark"), area=box("sq-area",photo,mark);
    let point,rect=r.region;
    function paint(){
      mark.hidden=!rect;
      if(rect) Object.assign(mark.style,{left:pct(rect[0]),top:pct(rect[1]),width:pct(rect[2]),height:pct(rect[3])});
    }
    const position=e=>{
      const b=photo.getBoundingClientRect();
      return [(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height].map(v=>Math.max(0,Math.min(1,v)));
    };
    area.onpointerdown=e=>{area.setPointerCapture(e.pointerId);point=position(e);};
    area.onpointermove=e=>{
      if(!point) return;
      const [x,y]=position(e),[a,b]=point;
      rect=[Math.min(x,a),Math.min(y,b),Math.abs(x-a),Math.abs(y-b)]; paint();
    };
    area.onpointerup=area.onpointercancel=()=>{point=null;};
    paint();
    const update=rect=>save({op:"crop",item:r.id,sha,rect});
    content.replaceChildren(box("sq-confirm",title(r.name+"  /  "+r.crop.replaceAll("_"," ")),
      small("Drag over the approved image. Future shots using this detail and Library version will share the crop."),
      area,row(btn("Cancel",{onclick:draw}),btn("Use automatic crop",{onclick:()=>update(null)}),
        btn("Save region",{main:true,onclick:()=>rect?update(rect):status.textContent="Draw a region first."}))));
  }
  function draw(){
    const scene=active(), ids=scene.shots.filter(i=>panel.shots[i]), sh=p.shots[id], shot=panel.shots[id];
    const f=shot.facts, report=shot.report, v=sh.still.versions.find(x=>x.n===shot.n);
    const links=S.data.connections?.[id]||[], selected=links.find(r=>r.id===ref&&r.file);
    const edit=v?.provenance?.revision;
    const parent=edit&&sh.still.versions.find(x=>x.n===edit.parent&&x.sha256===edit.sha256);
    const choose=i=>{id=i;ref="";overlay=false;draw();};
    const scenes=p.scenes.filter(s=>s.shots.some(i=>panel.shots[i]));
    const all=scenes.flatMap(s=>s.shots);
    const todo=keys=>keys.filter(i=>panel.shots[i]?.sources?.length&&!panel.shots[i].report);
    const ready=reviewQueue(ids,panel.shots);
    const bar=row(h("select",{"aria-label":"Scene",onchange:e=>choose(e.target.value)},
      scenes.map((s,i)=>option(s.shots[0],String(i+1).padStart(2,"0")+"   /   "+(s.title||s.place||s.id),scene.shots[0]))),
      btn("Check scene · "+todo(ids).length,{disabled:!todo(ids).length,onclick:()=>check(todo(ids))}),
      btn("Check film · "+todo(all).length,{disabled:!todo(all).length,quiet:true,onclick:()=>check(todo(all))}),
      btn("Queue reviewed · "+ready.length,{disabled:!ready.length,title:"Approved and accepted stills with no takes",onclick:()=>queue(ready)}));
    const preview=selected?.crop?"/ads/api/shot/detail_preview?"+new URLSearchParams({name,id,item:ref,sha:f.subjects[ref]?.sha||p.library[ref].versions.find(x=>x.n===selected.n)?.sha256,region:JSON.stringify(selected.region)}):selected?media(selected.file,680):null;
    const frame=box("sq-picture",v?h("img",{src:media(v.file,1024),alt:sh.title||id}):small("No opening image"));
    if(v){
      const photo=frame.firstElementChild;
      const fit=()=>frame.style.setProperty("--ratio",photo.naturalWidth/photo.naturalHeight);
      if(photo.naturalWidth) fit(); else photo.onload=fit;
    }
    if(v&&overlay) for(const [key,b] of Object.entries(shot.boxes||{})){
      if(!Number.isFinite(b.y)||!b.h) continue;
      frame.append(h("span",{style:{left:pct(b.x),top:pct(b.y-b.h),height:pct(b.h)}},f.subjects[key]?.name||key));
    }
    if(v&&report?.precision_reframe&&!report.decision){
      const [x,y,span]=report.precision_reframe;
      frame.append(h("div",{cls:"sq-portrait-guide","aria-label":"Proposed crop",style:{
        left:pct(x),top:pct(y),width:pct(span),height:pct(span)}}));
    }
    const monitor=box("sq-monitor",box("sq-mat",frame),preview?box("sq-mat",h("img",{src:preview,alt:selected.name})):
      parent&&ref==="parent"?box("sq-mat",h("img",{src:media(parent.file,1024),alt:"Original v"+parent.n})):null);
    const tools=row(title(id+"   /   "+(sh.title||"Opening")),small(v?"v"+v.n+(shot.approved?" · Approved":" · Draft"):"Planned"),
      parent?btn(ref==="parent"?"Hide original":"Compare v"+parent.n,{quiet:true,onclick:()=>{ref=ref==="parent"?"":"parent";draw();}}):null,
      shot.boxes&&Object.keys(shot.boxes).length?btn(overlay?"Hide guides":"Blocking",{quiet:true,onclick:()=>{overlay=!overlay;draw();}}):null);
    const reel=box("sq-reel",ids.map(i=>{
      const r=panel.shots[i],im=p.shots[i].still.versions.find(x=>x.n===r.n);
      return h("button",{type:"button","aria-pressed":String(id===i),onclick:()=>choose(i),title:p.shots[i].title},
        im?h("img",{src:media(im.file,160),alt:""}):null,box("",title(i+(r.master?" ★":"")),
        small(r.report?.decision||r.report?.result||(r.problems?.length?"Check inputs":im?"Unchecked":"Planned"))));
    }));
    const left=box("sq-left",tools,monitor,reel);
    const right=box("sq-notes");
    right.append(row(title("Scale & contact"),btn("Spatial intelligence",{onclick:()=>{
      status.textContent="";
      content.replaceChildren(spatialPanel(ctx,sh,v,{back:draw,
        change:()=>{for(const node of S.root.querySelectorAll(".ar-card"))node.dispatchEvent(new Event("review-refresh"));},
        repair:result=>open(correction(result,repairReferences(p,id,links)))}));
    }})));
    const decide=value=>check([id],{decision:value,checked:report.checked});
    if(v)right.append(row(title("Detail inspection"),btn("Visual intelligence",{onclick:()=>{
      status.textContent="";
      content.replaceChildren(intelligence(ctx,p,id,v,{item:selected?.id,back:draw,
        repair:(result,r)=>open(correction({...result,subject:r.id},repairReferences(p,id,links)))}));
    }})));
    right.append(row(title("Opening review"),btn(report?"Recheck":"Compare details",{main:!report,disabled:!shot.sources?.length,onclick:()=>check([id],{refresh:!!report})})));
    if(report){
      right.append(box("sq-finding",title([report.result==="discrepancy"?"Possible mismatch":report.result,report.decision,report.visibility].filter(Boolean).join("  ·  ")),
        small([f.subjects[report.subject]?.name,report.region].filter(Boolean).join("  /  ")),h("p",{},report.observation),report.expected?small("Expected  ·  "+report.expected):null,
        report.correction?h("p",{},report.correction):null,
        creativePanel(report,r=>open(correction(r,repairReferences(p,id,links)))),
        statePanel(report,r=>open(correction(r,repairReferences(p,id,links)))),
        anatomyPanel(report,v,media,r=>open(correction(r,repairReferences(p,id,links))),r=>guidedRepair(ctx,id,v,report,r)),
        compositionPanel(report,r=>open(correction(r,repairReferences(p,id,links)))),
        row(report.decision?btn("Reopen",{onclick:()=>decide("")}):[btn("Accept",{onclick:()=>decide("accepted")}),btn("Mark intentional",{onclick:()=>decide("intentional")}),btn("Needs repair",{onclick:()=>decide("repair")})]),
        report.precision_reframe&&!report.decision?btn("Review crop",{onclick:async()=>{
          const {qualityLoop}=await import("./quality_loop.js");
          close();qualityLoop(ctx,sh,v,(key,n)=>go(key,null,n));
        }}):report.category!=="creative"&&(report.result!=="match"||report.decision==="repair")&&(!report.state_field||report.correction)?btn("Prepare edit",{onclick:()=>repairTarget(report)?
          guidedRepair(ctx,id,v,report,repairTarget(report)):open(correction(report,repairReferences(p,id,links)))}):null));
    }else right.append(small(v?"Compare with approved details, then accept or flag the result. Approval is separate.":"Open the shot to make a still."));
    const receipt=v?.provenance?.evidence;
    function source(x){
      if(x.composite) return "Collage · "+x.composite.map(source).join(", ");
      if(x.anchor) return "Anchor · "+x.anchor;
      if(x.parent) return "Source still · v"+x.parent;
      if(x.layout) return "Layout · v"+x.layout;
      const key=x.item||x.key;
      return [p.library[key]?.name||key||"File",x.n?"v"+x.n:"",x.detail?.replaceAll("_"," ")].filter(Boolean).join(" · ");
    }
    const intent=sh.continuity_intent||{};
    const transition=h("select",{"aria-label":"Transition"},["","continuous","reflection","flashback","time jump","new sequence"].map(t=>option(t,t||"Auto · "+f.transition,intent.transition||"")));
    const field=(label,value)=>h("textarea",{rows:2,maxlength:400,placeholder:label,"aria-label":label},value||"");
    const direction=field("Continuity direction",intent.direction),exit=field("Exit state",intent.exit);
    right.append(row(title("References"),small(selected?"Select again to close":"Select to compare")),
      ...links.map(r=>{
        const sha=p.library[r.id]?.versions?.find(x=>x.n===r.n)?.sha256;
        const ev=shot.evidence?.find(x=>x.item===r.id);
        const info=[ev?.status,r.inherited_from?"State from "+r.inherited_from:"",r.crop?.replaceAll("_"," "),r.region?"Custom":"",report?.inputs?.some(x=>x.id===r.id)?"Compared":""].filter(Boolean).join(" · ");
        return box("sq-link",h("button",{type:"button",disabled:!r.file,"aria-pressed":String(ref===r.id),onclick:()=>{ref=ref===r.id?"":r.id;draw();}},
          r.file?h("img",{src:media(r.file,132),alt:""}):null,box("",title(r.name),small(info||r.kind))),
          r.crop&&sha?btn("Correct crop",{quiet:true,onclick:()=>crop(r,sha)}):null);
      }),
      ...((shot.problems||[]).map(t=>h("small",{cls:"dir-warn"},t))),
      ...f.scale.map(r=>small("Standing at equal depth  ·  "+f.subjects[r.id].name+" at "+Math.round(100*r.ratio)+"% of "+f.subjects[r.reference].name)),
      ...(shot.handoffs||[]).map(t=>box("sq-finding",title(f.subjects[t.item].name+" · Cut "+t.cut+" · "+t.start+"–"+t.end+" s"),
        small(f.subjects[t.giver].name+" ("+t.from_hand+") → "+f.subjects[t.receiver].name+(t.to_hand?" ("+t.to_hand+")":"")))),
      row(btn("Open shot",{onclick:()=>open()}),shot.eligible?btn(shot.master?"Remove master":"Use as master",{onclick:()=>save({op:"master",on:!shot.master,sha:v.sha256})}):null),
      small(shot.anchor?"Compatible frame  ·  "+shot.anchor.id:"A master can guide later shots with the same cast and state."),
      receipt?.order?.length?h("details",{},h("summary",{},"Render inputs  ·  "+receipt.order.length+" files"),
        small("Verified "+new Date(receipt.verified_at*1000).toLocaleString()),
        receipt.order.map(x=>h("p",{title:x.file_sha},x.position+"  /  "+source(x.role)))):null,
      h("details",{},h("summary",{},"Opening, handoffs & exit  ·  "+f.transition),
        h("p",{},f.opening),Object.values(f.subjects).filter(s=>s.state||!s.opening).map(s=>h("p",{},title(s.name+(s.opening?"":" · Later only")),s.state)),
        f.cuts.map(c=>h("p",{},title("Cut "+c.n+(c.transfer?" · Handoff cue":"")),c.action)),small("Exit  ·  "+f.exit),
        transition,direction,exit,btn("Save direction",{onclick:()=>save({op:"intent",direction:direction.value,exit:exit.value,transition:transition.value})})));
    const pos=content.querySelector(".sq-notes")?.scrollTop||0;
    content.replaceChildren(bar,box("sq-grid",left,right));
    if(content.dataset.shot===id) right.scrollTop=pos;
    content.dataset.shot=id;
    const here=reel.querySelector('[aria-pressed="true"]');
    if(here) reel.scrollLeft=here.offsetLeft-reel.offsetLeft-reel.clientWidth/2+here.offsetWidth/2;
  }
  run(load);
}
