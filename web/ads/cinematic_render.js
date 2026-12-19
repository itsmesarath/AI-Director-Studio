import {h,btn} from "./ui.js";

const row=(...kids)=>h("div",{cls:"dc-row"},...kids);
const column=(...kids)=>h("div",{style:{display:"grid",gap:"10px",minWidth:0}},...kids);
const fields=(...kids)=>h("div",{style:{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(150px,100%),1fr))",gap:"12px"}},...kids);
const label=(title,input)=>h("label",{style:{display:"grid",gap:"5px",minWidth:0}},h("small",{},title),input);
const choice=(rows,value)=>{
  const el=h("select",{style:{width:"100%",minWidth:0}},rows.map(([key,title])=>h("option",{value:key},title)));
  el.value=String(value);
  return el;
};

export function cinematicCard(ctx,stamp,r,chat){
  const rebuild=r.transfer==="reconstruct",align=r.transfer==="preserve";
  const timing=r.rebuild||r.preserve||{};
  const draft=choice((r.candidates||[]).map(n=>[n,"H3 take "+n]),timing.draft);
  const limit=h("input",{type:"number",min:1,max:24,step:1,required:true,value:timing.limit||18});
  const track=Object.fromEntries((rebuild?["face","hands","gaze","blink"]:["head","wave","independent"]).map(key=>{
    const box=h("input",{type:"checkbox",style:{width:"16px",height:"16px"}});
    box.checked=!!timing[key];
    return [key,box];
  }));
  function faceOptions(){
    for(const k of ["gaze","blink"]){
      track[k].disabled=!track.face.checked;
      if(track[k].disabled)track[k].checked=false;
    }
  }
  if(rebuild){faceOptions();track.face.addEventListener("change",faceOptions);}
  const timingPanel=rebuild?column(h("strong",{},"Neural facial and hand reconstruction"),
    h("small",{},"Anime-Realistic · Grounding DINO Tiny"),label("Source draft",draft),
    fields(...Object.entries({face:"Eyes & expression",hands:"Hands & fingers",gaze:"Partner gaze",blink:"Blink"}).map(
      ([key,title])=>h("label",{cls:"dc-row"},track[key],title))),
    h("small",{},"Tracks the cast and redraws visible features. Use on silent, locked shots with unobstructed faces and empty hands. Check wrist edges and skipped frames.")):column(h("strong",{},"Neural performance preservation"),
    h("small",{},"Anime-Realistic · DINOv2 Small · 24 fps"),
    fields(label("Source draft",draft),label("Max shift in frames",limit)),
    ...Object.entries({head:"Head movement",wave:"Waving hand",independent:"Time separated actors independently"}).map(
      ([key,title])=>h("label",{cls:"dc-row"},track[key],title)),
    h("small",{},"Studio matches the timing of visible changes to the rig. Overlapping actors share a clock. Frames can be skipped or held. Missing expressions and fingers cannot be recreated here."));
  function timingReview(data){
    if(data.rebuild)return column(h("strong",{},"Detail coverage · Input take "+data.draft),
      ...data.regions.map(x=>column(h("strong",{},x.actor+" · "+x.region.replace("Hand"," hand")+" · "+x.frames+"/"+data.frames),
        x.skipped.length?h("small",{},"Unchanged frames · "+x.skipped.join(", ")):null)));
    const frame=n=>n==null?"unclear":"f"+Math.round(n);
    return column(h("strong",{},data.model+" · H3 take "+data.draft),
      h("small",{},data.seam==null?"Shared timing":"Independent timing"),
      ...data.regions.map(x=>column(h("strong",{},x.actor+" · "+x.region),
        h("small",{},"Rig "+frame(x.rig)+"   /   H3 "+frame(x.input)+(data.changed?"   /   Result "+frame(x.output):"")))),
      h("small",{},"Frames show the estimated centre of each movement. Check eye contact and hand anatomy visually."));
  }
  const post=data=>ctx.post("/ads/api/director/cinematic",{...stamp,id:r.shot,...data});
  const style=choice(r.options.map(x=>[x.id,x.name]),r.style);
  const transfer=choice([["cinematic","Cinematic · Ideogram + H3"],["exact","Precision · Exact rig timing"],["guided","Precision · Guide H3"]],r.transfer||"cinematic");
  const number=choice([["3","3 poses"],["5","5 poses"],["7","7 poses · Precision"]],r.keys);
  const size=choice([["hd","1080p · Real-ESRGAN"],["native","H3 native"]],r.hd?"hd":"native");
  const seed=h("input",{type:"number",min:1,max:2147483647,step:1,required:true,value:r.seed,style:{width:"100%"}});
  const notes=h("textarea",{rows:3,maxlength:650,placeholder:"Lighting, weather, materials and details to protect…"});
  notes.value=r.notes||"";
  const hint=h("small",{});
  const switches={face:"Expression & eyes",hands:"Finger movement",hair:"Hair movement",wardrobe:"Costume details",lighting:"Match environment light"};
  const options=Object.fromEntries(Object.keys(switches).map(k=>{
    const box=h("input",{type:"checkbox",style:{width:"16px",height:"16px",accentColor:"var(--accent)"}});
    box.checked=!!r.refine?.[k];
    return [k,box];
  }));
  const toggle=on=>Object.values(options).forEach(box=>{box.checked=on;});
  const panel=h("details",{open:Object.values(options).some(box=>box.checked)},
    h("summary",{},"Character refinement"),
    column(fields(...Object.entries(options).map(([k,box])=>h("label",{cls:"dc-row"},box,switches[k]))),
      row(btn("Enable all",{quiet:true,onclick:()=>toggle(true)}),btn("Use original",{quiet:true,onclick:()=>toggle(false)})),
      h("small",{},"Applies to the whole cast. Exact timing preserves the animated rig. H3 can change fine details.")));
  const performance={proportions:"Facial proportions",balance:"Weight shifts",gaze:"Partner gaze",reaction:"Reaction timing",portraits:"Ideogram portraits + H3"};
  const cues=Object.fromEntries(Object.keys(performance).map(key=>{
    const box=h("input",{type:"checkbox",style:{width:"16px",height:"16px",accentColor:"var(--accent)"}});
    box.checked=!!r.realism?.[key];
    return [key,box];
  }));
  const realism=h("details",{open:Object.values(cues).some(box=>box.checked)},
    h("summary",{},"Cinematic character realism"),
    column(fields(...Object.entries(cues).map(([k,box])=>h("label",{cls:"dc-row"},box,performance[k]))),
      h("small",{},"Partner gaze uses two actors. Portraits use approved Library images for one or two people. Ideogram redraws each Blender pose with those identities before H3 animates it. Try a look test first.")));
  cues.portraits.addEventListener("change",()=>{if(cues.portraits.checked){transfer.value="guided";sync();}});
  const gallery=fields();
  function showCast(rows){
    gallery.replaceChildren(...(rows||[]).map(x=>{
      const url=ctx.media(x.file);
      return h("a",{href:url,download:x.name+" - casting.png"},column(
        h("img",{src:url,alt:x.name+" casting reference",style:{width:"100%",height:"168px",objectFit:"contain",background:"#101216",borderRadius:"8px"}}),
        h("small",{},x.name+" · Portrait")));
    }));
  }
  let priorStyle=style.value;
  function sync(){
    const precise=transfer.value!=="cinematic",exact=transfer.value==="exact";
    if(precise&&!style.disabled){priorStyle=style.value;style.value="anime_realistic";}
    if(!precise&&style.disabled)style.value=priorStyle;
    style.disabled=precise;
    panel.hidden=!precise;
    realism.hidden=!precise;
    if(transfer.value!=="guided")cues.portraits.checked=false;
    number.children[2].disabled=!precise;
    if(!precise&&number.value==="7")number.value="5";
    size.disabled=exact;
    if(exact)size.value="hd";
    size.children[0].textContent=exact?"1080p · Blender":"1080p · Real-ESRGAN";
    hint.textContent=precise?"Use a locked camera and character actors only. Describe the empty setting below. "+
      (exact?"Each frame uses the Blender rig. Pose count controls review samples.":"H3 follows the selected poses. Small gestures and timing can change."):"Ideogram styles each pose before H3 animates the shot.";
  }
  transfer.addEventListener("change",sync);
  sync();
  const progress=h("small",{role:"status"}), images=fields(), actions=row(), result=column();
  const clip=(file,alt)=>h("video",{src:ctx.media(file),controls:true,playsinline:true,preload:"metadata","aria-label":alt,
    style:{width:"100%",maxHeight:"35vh",borderRadius:"10px",background:"#101216"}});
  const form=h("fieldset",{style:{padding:0,margin:0,border:0,minWidth:0}},
    align||rebuild?timingPanel:column(label("Motion transfer",transfer),hint,fields(label("Visual style",style),label("Guide frames",number)),fields(label("Silent video",size),label("Seed",seed)),
      panel,realism,label("Direction",notes),h("small",{},"Run a look test to see one frame. Matching backgrounds are reused when you render. The cut stays unchanged until you keep a draft.")));
  const card=column(row(h("strong",{},r.shot+" · Cinematic render"),h("small",{},"Blender take "+r.source+" · "+r.frames+" frames")),
    h("details",{},h("summary",{},"Source performance"),clip(r.file,"Blender performance")),form,gallery,images,progress,actions,result);
  let pending=false;
  const takes=ctx.S.data.project.shots[r.shot].takes;
  const prior=takes.filter(t=>t.status==="draft"&&t.provenance?.engine==="Cinematic Render");
  function compare(data,motion){
    const source=takes.find(t=>t.n===data.source)?.file||r.file;
    const stamp=h("output",{},"Frame 0");
    const slider=h("input",{type:"range",min:0,max:motion.frames-1,step:1,value:0,"aria-label":"Compare motion frame",
      style:{width:"100%",accentColor:"var(--accent)"}});
    const view=(file,title)=>h("video",{src:ctx.media(file),playsinline:true,preload:"metadata","aria-label":title,
      style:{width:"100%",background:"#101216",borderRadius:"8px",maxHeight:"32vh"}});
    const left=view(source,"Blender source frame"),right=view(data.file,"Transferred frame");
    function seek(index){
      slider.value=String(index);
      stamp.textContent="Frame "+index+"  ·  "+(index/24).toFixed(2)+" s";
      for(const player of [left,original,right])if(player)player.currentTime=(index+.25)/24;
    }
    slider.addEventListener("input",()=>seek(Number(slider.value)));
    const input=takes.find(t=>t.n===data.review?.performance?.draft);
    const original=input&&input.file!==data.file?view(input.file,"H3 input"):null;
    const markers=motion.poses.map(i=>btn(String(i),{quiet:true,onclick:()=>seek(i)}));
    const viewport=(title,video)=>column(h("small",{},title),h("div",{style:{overflow:"hidden",lineHeight:"0",borderRadius:"8px"}},video));
    function inspect(box){
      for(const v of [left,original,right]){
        if(!v)continue;
        if(!box){v.style.transform="";continue;}
        const [x,y,r,b]=box;
        const scale=Math.min(5,.86/Math.max(r-x,b-y));
        const pan=centre=>Math.min((scale-1)*50,Math.max((1-scale)*50,(.5-centre)*100*scale));
        v.style.transform="translate("+pan((x+r)/2)+"%,"+pan((y+b)/2)+"%) scale("+scale+")";
      }
    }
    const regions=data.review?.performance?.regions?.filter(x=>x.box)||[];
    return h("details",{},h("summary",{},"Compare motion frame by frame"),
      column(fields(viewport("Blender",left),original?viewport("H3 input",original):null,viewport(data.review?.performance?.rebuild?"Reconstructed":data.review?.performance?.changed?"Aligned":"Transfer",right)),slider,stamp,
        regions.length?column(row(btn("Full frame",{onclick:()=>inspect(null)}),h("small",{},data.review?.performance?.rebuild?"Inspect details and skipped frames":"Inspect large visual changes")),
          ...regions.map(x=>row(btn(x.actor+" · "+x.region,{onclick:()=>inspect(x.box)}),
            ...x.inspect.map(i=>btn("f"+i,{quiet:true,onclick:()=>{inspect(x.box);seek(i);}}))))):null,
        row(h("small",{},"Jump to pose"),...markers)));
  }
  function review(data){
    const summary=data.review||{};
    showCast(summary.portraits);
    if(data.guides){
      images.replaceChildren();
      progress.textContent="";
    }
    const guideReview=data.rigGuides?.length?h("details",{},h("summary",{},"Compare Blender and Ideogram poses"),
      column(...data.rigGuides.map((pose,i)=>column(h("small",{},"Frame "+pose.frame),
        fields(...[pose,data.guides[i]].map((item,j)=>h("a",{href:ctx.media(item.file),download:(j?"ideogram-":"blender-")+pose.frame+".png"},
          h("img",{loading:"lazy",src:ctx.media(item.file),alt:(j?"Ideogram":"Blender")+" frame "+pose.frame,style:{width:"100%",borderRadius:"8px"}})))))))):null;
    const keep=btn("Keep opening and take",{main:true,onclick:async()=>{
      if(pending||!chat.here())return;
      pending=true;keep.disabled=true;
      try{
        await post({op:"keep",rev:data.rev,version:data.version,take:data.take,confirm:"KEEP_3D_PAIR"});
        await chat.done(r.shot+" · Cinematic take kept");
      }catch(e){keep.disabled=false;progress.textContent=e.message;}finally{pending=false;}
    }});
    result.replaceChildren(column(h("strong",{},"Draft "+data.take+" · Continuity review"),clip(data.file,"Cinematic draft"),
      h("small",{},Object.entries(summary.checks||{}).map(([k,v])=>k+" · "+v).join("   /   ")),
      summary.motion?h("small",{},"Motion · "+summary.motion.mode+" · "+summary.motion.frames+" frames · Poses "+summary.motion.poses.join(", ")+
        (summary.motion.overlap==null?"":" · Motion overlap "+Math.round(summary.motion.overlap*100)+"% (changed regions over time)")):null,
      summary.motion?compare(data,summary.motion):null,
      summary.performance?timingReview(summary.performance):null,
      guideReview,
      summary.refine?.some(k=>switches[k])?h("small",{},"Refinements · "+summary.refine.map(k=>switches[k]).filter(Boolean).join(" / ")):null,
      summary.realism?h("small",{},"Realism · "+summary.realism.map(k=>performance[k]).join(" / ")):null,
      summary.retriedFrames?.length?h("small",{},"Wave guides retried · "+summary.retriedFrames.join(", ")):null,
      summary.poses?h("small",{},"Guides · "+summary.poses.status+" · "+summary.poses.notes):null,
      h("p",{},summary.notes||"Inspect the animation before selecting it."),
      row(keep,btn("Leave as draft",{quiet:true,onclick:()=>chat.done("Draft saved in "+r.shot)}))));
  }
  function ready(){
    actions.replaceChildren(btn(rebuild?"Preview details":align?"Check timing":"Look test",{main:!!r.lookOnly,onclick:()=>run(true)}),
      btn(rebuild?"Reconstruct draft":align?"Save improved draft":"Render cinematic draft",{main:!r.lookOnly,onclick:()=>run(false)}),
      btn("Check progress",{quiet:true,onclick:()=>run(null)}));
    for(const t of prior)actions.append(btn("Review draft "+t.n+" · "+(t.provenance.settings?.realism?"realism · ":t.provenance.settings?.refine?"refined · ":"")+(t.provenance.settings?.transfer||"cinematic"),{quiet:true,onclick:()=>review({
      rev:stamp.rev,version:t.provenance.opening,take:t.n,file:t.file,source:t.provenance.settings?.take,review:t.provenance.review,
      guides:t.provenance.guides,rigGuides:t.provenance.settings?.rigGuides})}));
  }
  async function run(test,reviewedGuides=null){
    if(pending||!chat.current())return;
    if(test!==null&&!rebuild&&!(align?limit:seed).reportValidity())return;
    pending=true;form.disabled=true;
    chat.lock(true,"Cinematic render · "+r.shot);
    actions.replaceChildren();result.replaceChildren();images.replaceChildren();showCast([]);
    progress.textContent="Checking the performance…";
    let saved=false,blocked=null;
    try{
      let {job}=await post(test===null?{op:"status"}:rebuild?{op:"start",source:r.source,transfer:"reconstruct",style:"anime_realistic",notes:"",
        rebuild:{draft:Number(draft.value),...Object.fromEntries(Object.entries(track).map(([k,v])=>[k,v.checked]))},
        seed:r.seed,keys:5,hd:r.hd,lookOnly:test,confirm:"RENDER_CINEMATIC_DRAFT"}:align?{op:"start",source:r.source,transfer:"preserve",style:"anime_realistic",notes:"",
        preserve:{draft:Number(draft.value),limit:Number(limit.value),head:track.head.checked,wave:track.wave.checked,independent:track.independent.checked},
        seed:r.seed,keys:5,hd:r.hd,lookOnly:test,confirm:"RENDER_CINEMATIC_DRAFT"}:{op:"start",source:r.source,transfer:transfer.value,style:style.value,notes:notes.value.trim(),
        refine:transfer.value==="cinematic"?{}:Object.fromEntries(Object.entries(options).map(([k,v])=>[k,v.checked])),
        realism:transfer.value==="cinematic"?{}:Object.fromEntries(Object.entries(cues).map(([k,v])=>[k,v.checked])),
        keys:Number(number.value),hd:size.value==="hd",seed:Number(seed.value),lookOnly:test,reviewedGuides,confirm:"RENDER_CINEMATIC_DRAFT"});
      const stop=btn("Stop after this step",{onclick:async()=>{
        try{await post({op:"stop",token:job.token});stop.disabled=true;}catch(e){progress.textContent=e.message;}
      }});
      const bar=h("progress",{"aria-label":"Styled poses",max:job.total||1});
      actions.replaceChildren(...(align?[stop]:[bar,stop]));
      let shown=0,castCount=0;
      while(chat.here()){
        const rows=job.images||[];
        if(job.portraits?.length>castCount){showCast(job.portraits);castCount=job.portraits.length;}
        bar.value=rows.length;
        progress.textContent=job.error||job.stage||"No active cinematic render for this shot.";
        for(const x of rows.slice(shown)){
          const url=ctx.media(x.file);
          images.append(h("a",{href:url,download:"pose-"+x.frame+".png"},column(
            h("img",{src:url,alt:"Styled frame "+x.frame,style:{width:"100%",borderRadius:"8px"}}),h("small",{},"Frame "+x.frame))));
        }
        shown=rows.length;
        if(!job.running){
          if(job.blockedGuides)blocked=job.token;
          if(job.detailPreview)result.replaceChildren(timingReview(job.detailPreview));
          if(job.audit){
            const input=takes.find(t=>t.n===job.audit.draft);
            result.replaceChildren(column(timingReview(job.audit),input?compare({file:input.file,review:{performance:job.audit}},
              {frames:job.audit.frames,poses:input.provenance?.guides?.map(g=>g.frame)||[]}):null));
          }
          if(job.result){saved=true;actions.replaceChildren();review(job.result);}
          break;
        }
        await new Promise(resolve=>setTimeout(resolve,2000));
        if(!chat.here())break;
        ({job}=await post({op:"status"}));
      }
    }catch(e){progress.textContent=e.message;}
    finally{
      pending=false;
      form.disabled=saved;
      if(!saved)ready();
      if(blocked)actions.append(btn("I reviewed these poses · Continue to H3",{onclick:()=>run(false,blocked)}));
      if(chat.here())chat.lock(false);
    }
  }
  ready();
  return card;
}
