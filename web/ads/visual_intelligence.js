import {h,btn} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const note=text=>h("small",{},text);
const row=(...kids)=>box("vi-row",kids);
const label=text=>h("strong",{},text);
const jpeg=(data,alt)=>h("img",{src:"data:image/jpeg;base64,"+data,alt,draggable:"false"});
const engines={owl:"OWLv2",grounding:"Grounding DINO",reference:"OWLv2 · design",sam:"SAM 2.1",dino:"DINOv2"};
const clamp=x=>Math.max(0,Math.min(1,x));

export function detailSummary(c){
  return ["View "+c.view,c.design,c.label,c.matches+" / "+c.frames.length+" located"].filter(Boolean).join(" · ");
}

function evidence(c,clip,seek){
  const shots=c.examples.map(e=>{
    const caption=(clip?"Frame "+e.frame:"Opening")+(e.located?"":" · Full frame");
    const parts=[jpeg(e.image,caption),note(caption)];
    return clip&&seek?h("button",{type:"button",title:"Go to "+caption,onclick:()=>seek(e.frame)},...parts):box("",...parts);
  });
  return box("vi-score",label(detailSummary(c)),box("vi-examples",shots),
    c.flags.map(t=>h("p",{cls:"af-warning"},t)),h("p",{},c.observation),c.metrics.map(note));
}

export function selection(start,end){
  const [x,y]=start.map(clamp), [r,b]=end.map(clamp);
  return [Math.min(x,r),Math.min(y,b),Math.abs(x-r),Math.abs(y-b)];
}
export function agreement(a,b){
  if(!a||!b||a.source===b.source||[a.source,b.source].includes("reference")) return false;
  const [x,y,w,h]=a.box,[r,s,u,v]=b.box;
  const overlap=Math.max(0,Math.min(x+w,r+u)-Math.max(x,r))*Math.max(0,Math.min(y+h,s+v)-Math.max(y,s));
  return overlap>0 && overlap/(w*h+u*v-overlap)>=.5;
}
function mark(rect){
  const [left,top,width,height]=rect.map(f=>(100*f)+"%");
  return h("span",{cls:"vi-mark",style:{left,top,width,height}});
}

export function intelligence(ctx,p,id,version,{frame=null,item,back,repair,seek,initial}={}){
  const clip=frame!==null;
  const spec={name:p.name,created:p.created,rev:p.rev,id,n:version.n,sha:version.sha256,kind:clip?"take":"still",frame};
  const panel=box("vi-panel"), stage=box("vi-stage"), strip=box("vi-strip"), side=box("vi-side");
  const status=h("small",{role:"status","aria-live":"polite"});
  const screen=box("vi-screen",stage,strip);
  const grid=box("vi-grid",screen,side);
  panel.append(row(back?btn("Back to scene",{quiet:true,onclick:back}):null,label(id+"   /   "+p.shots[id].title),
    note(clip?"Take "+version.n:"Still "+version.n)),grid,status);
  let data,query="",rect,found=[],selected=-1,frames=[],index=0,report,busy=false,mask=true;
  const design=()=>data.choices.find(r=>r.id===data.item);
  let checks=null,offer=null,preview=null,saved=null;
  const reset=()=>{frames=[];index=0;report=null;checks=null;offer=null;preview=null;saved=null;};
  async function run(action,params,apply){
    if(busy)return;
    busy=true;grid.inert=true;panel.setAttribute("aria-busy","true");
    status.textContent={open:"Reading the approved designs…",detect:"Looking for candidates with OWLv2 and Grounding DINO…",
      focus:clip?"Tracking this detail within the shot…":"Isolating the shape and comparing the design…",
      verify:"Measuring directed views and reviewing the details locally…",
      preview_repair:"Assembling an alternate view and checking hand contact…",
      save_repair:"Adding a new draft while keeping the original…",
      ai:"Reviewing the selected detail locally…"}[action];
    try{
      const answer=await ctx.post("/ads/api/continuity/vision",{...spec,action,item:data?.item,...params});
      if(!panel.isConnected)return;
      const errors=Object.entries(answer.errors||{}).map(([k,msg])=>engines[k]+" • "+msg);
      status.textContent=errors.join("   /   ") || (answer.cached?"Saved local result":answer.seconds?
        "Local "+answer.device.toUpperCase()+" · "+answer.seconds+" s":"Review only · Approvals stay unchanged");
      await apply(answer);
      draw();
    }catch(e){
      status.textContent=e.message||String(e);
      if(!data)side.replaceChildren(btn("Retry",{onclick:()=>load()}));
      else draw();
    }finally{
      busy=false;grid.inert=false;panel.removeAttribute("aria-busy");
    }
  }
  function load(key){
    run("open",key===undefined?{}:{item:key},a=>{
      data=a;query=design()?.query||"";rect=initial||null;initial=null;found=[];selected=-1;reset();
      spec.frame=a.frame;
    });
  }
  function detect(){
    run("detect",{query:query.trim()},a=>{
      reset();found=a.detections;selected=-1;rect=null;
      if(!found.length)status.textContent+=" · No candidates. Draw a box on the frame.";
    });
  }
  function focus(){
    run("focus",{rect},a=>{frames=a.samples;index=0;mask=true;});
  }
  function review(){
    run("ai",{rect},a=>{report=a.report;});
  }
  function picture(){
    const sample=frames[index], area=box("vi-area");
    const im=jpeg(index?sample.image:data.image,"Frame for selection");
    im.onload=()=>area.style.setProperty("--ratio",im.naturalWidth/im.naturalHeight);
    area.append(im);
    if(mask&&sample?.mask)area.append(h("img",{cls:"vi-mask",src:"data:image/png;base64,"+sample.mask,alt:"Tracked shape"}));
    const bounds=index?sample.bounds:rect;
    if(bounds)area.append(mark(bounds));
    let anchor;
    const point=e=>{
      const b=area.getBoundingClientRect();
      return [(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height];
    };
    if(!index){
      area.onpointerdown=e=>{
        if(e.button!==0||!e.isPrimary)return;
        area.setPointerCapture(e.pointerId);anchor=point(e);
      };
      area.onpointermove=e=>{
        if(!anchor||!e.isPrimary)return;
        area.querySelector(".vi-mark")?.remove();
        area.append(mark(selection(anchor,point(e))));
      };
      area.onpointerup=e=>{
        if(!anchor||!e.isPrimary)return;
        const next=selection(anchor,point(e));anchor=null;
        if(Math.min(...next.slice(2))>=.01){reset();rect=next;selected=-1;status.textContent="Manual selection";}
        draw();
      };
      area.onpointercancel=()=>{anchor=null;draw();};
    }
    const meta=clip?"Frame "+(sample?.frame??spec.frame):"Opening";
    stage.replaceChildren(area,box("vi-caption",meta));
    strip.replaceChildren(...frames.map((s,i)=>h("button",{type:"button","aria-pressed":String(index===i),
      title:s.bounds?"Sample "+(i+1):"Shape unavailable",onclick:()=>{index=i;draw();}},
      jpeg(s.image,""),note(clip?"F "+s.frame:"Still"),s.similarity!=null?note(s.similarity.toFixed(2)):null)));
    strip.hidden=frames.length<2;
  }
  function draw(){
    const r=design(),sample=frames[index],has=k=>data.models.includes(k);
    picture();
    const picker=h("select",{"aria-label":"Approved design",onchange:e=>load(e.target.value)},
      h("option",{value:""},"No design · locate only"),
      data.choices.map(c=>h("option",{value:c.id,selected:c.id===data.item,disabled:c.changed},
        c.name+" · v"+c.n+(c.changed?" · pin changed":""))));
    const find=btn("Find detail",{main:!rect,disabled:!query.trim()||(!has("owl")&&!has("grounding")),onclick:detect});
    const input=h("input",{"aria-label":"Object to find",value:query,placeholder:"Object name",maxlength:48,
      oninput:e=>{query=e.target.value;find.disabled=!query.trim()||(!has("owl")&&!has("grounding"));},
      onkeydown:e=>{if(e.key==="Enter"&&!find.disabled)detect();}});
    const content=[row(label("Approved design"),note(r?.crop?.replaceAll("_"," ")||"")),picker];
    const available=has("grounding")&&has("dino")&&data.reviewer;
    content.push(row(btn(clip?"Verify shot details":"Verify opening details",{disabled:!available,
      onclick:()=>run("verify",{item:null},a=>{reset();checks=a.checks;offer=a.repair;})})),
      note("Uses the shot direction and linked designs. The manual selection below stays separate."));
    if(checks){
      if(offer){
        const section=box("vi-score",label("Repair missing view "+offer.view),
          note("Use take "+offer.donor+" from "+(offer.start/24).toFixed(2)+" to "+(offer.stop/24).toFixed(2)+" s of the original. Other frames and audio stay in place."),
          offer.rejected?h("p",{cls:"af-warning"},"This alternate was rejected for camera movement. Check the framing before saving."):null);
        if(!preview)section.append(btn("Preview repair",{onclick:()=>run("preview_repair",{key:offer.key},a=>{preview=a;})}));
        else{
          section.append(h("video",{controls:true,preload:"metadata",style:{width:"100%",maxHeight:"36vh"},
            src:"data:video/mp4;base64,"+preview.video}),note("Silent comparison · "+detailSummary(preview.check)),
            h("p",{},preview.check.observation));
          for(const flag of preview.check.flags)section.append(h("p",{cls:"af-warning"},flag));
          if(saved)section.append(label("Saved as draft "+saved+" · Original still kept"));
          else section.append(btn("Save as new draft",{onclick:()=>run("save_repair",
            {key:offer.key,sha:preview.sha,confirm:"SAVE_DRAFT"},async a=>{
              saved=a.n;
              if(ctx.S.name===p.name)await ctx.reload();
              status.textContent="Draft saved. Reopen this view to check another version.";
            })}));
        }
        content.push(section);
      }
      content.push(...checks.map(c=>evidence(c,clip,seek)));
      content.push(note(checks.length?"Sampled details only. Inspect obscured fingers and brief actions in the original.":
        "No directed detail found. Select a region below to compare it yourself."));
    }
    if(r)content.push(box("vi-compare",box("",jpeg(data.reference,"Approved design"),note("Reference")),
      sample?.crop?box("",jpeg(sample.crop,"Selected detail"),note(clip&&sample.bounds?"Tracked crop":"Selection")):
        note(sample?"No shape in this sample":r.state||"The image guides the search. Check that the selected detail belongs to this subject.")));
    const insertAt=content.length;
    if(r?.state&&sample)content.push(note(r.state));
    if(data.scale?.length&&!clip)content.push(note("At equal depth · "+data.scale.map(s=>
      p.library[s.id].name+" is "+Math.round(s.ratio*100)+"% of "+p.library[s.reference].name+"’s height").join(" · ")));
    content.push(row(input,find),note("Select a candidate or drag a box on the first frame."));
    if(!clip&&r?.earlier)content.push(note("AI review also uses the approved "+r.earlier+" frame for context."));
    if(found.length){
      const results=box("vi-results",found.map((a,i)=>{
      const both=found.some(b=>agreement(a,b));
      return h("button",{type:"button","aria-pressed":String(selected===i),onclick:()=>{
        reset();rect=a.box;selected=i;draw();status.textContent="Candidate selected · Check the box before comparing.";
      }},label(String(i+1).padStart(2,"0")),engines[a.source],note(a.source==="reference"?"Best region":(both?"Overlap · ":"")+a.score.toFixed(2)));
      }));
      const help=note("Overlap means both detectors found a similar area. Scores are model-specific.");
      if(sample||report)content.push(h("details",{},h("summary",{},(selected<0?"Manual selection":"Candidate "+(selected+1))+" · See all regions"),results,help));
      else content.push(results,help);
    }
    if(rect){
      const start=content.length;
      content.push(row(btn(clip?"Track detail":"Inspect shape",{main:!frames.length,disabled:index>0||(!has("sam")&&!(r&&has("dino"))),onclick:focus}),
        btn("Review with AI",{disabled:!r||!data.reviewer||index>0,onclick:review})));
      if(sample){
        content.push(row(sample.mask?btn(mask?"Hide mask":"Show mask",{quiet:true,onclick:()=>{mask=!mask;draw();}}):note("No shape found"),
          clip?btn("Go to frame",{quiet:true,onclick:()=>seek(sample.frame)}):null));
        if(sample.similarity!=null)content.push(box("vi-score",row(label("Design similarity"),label(sample.similarity.toFixed(3))),
          note("DINOv2 cosine · −1 to 1. Higher means more alike. Angle, lighting and crop affect this value.")));
        if(clip)content.push(note("Up to eight samples over two seconds, stopping before a directed cut. Select the first frame to change the box or ask AI."));
      }
      if(report&&!index)content.splice(start,0,box("vi-score",label(({match:"Looks consistent",unclear:"Unclear",discrepancy:"Possible mismatch"})[report.result]),
        h("p",{},report.observation),report.correction?h("p",{},report.correction):null,
        report.correction&&repair?btn("Draft a repair",{onclick:()=>repair(report,r)}):null,note(report.model)));
      if(sample||report)content.splice(insertAt,0,...content.splice(start));
    }
    content.push(box("vi-models",Object.keys(engines).filter(k=>k!=="reference").map(k=>
      note(engines[k]+(has(k)?"":" · files missing"))),note(data.reviewer||"Local AI unavailable")));
    side.replaceChildren(...content);
    side.scrollTop=checks||sample||report||(!found.length&&!rect)?0:side.scrollHeight;
  }
  load(item);
  return panel;
}
