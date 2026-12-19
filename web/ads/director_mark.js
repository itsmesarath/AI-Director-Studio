import {h,btn} from "./ui.js";

export function qualityDetails(q){
  if(!q)return null;
  const label={pass:"Passed",failed:"Problem found",unclear:"Needs review"}[q.status]||"Needs review";
  return h("details",{cls:"dm-contact",open:q.status!=="pass"},
    h("summary",{},"Visual integrity · "+label),
    h("div",{cls:"t-meta"},"Checks anatomy and joins. Verify wardrobe and story details separately."),
    h("div",{},q.evidence),q.defect?h("strong",{},q.defect):null,
    ...Object.entries(q.checks||{}).map(([k,v])=>h("div",{},k+" · "+v)),
    q.edge?h("div",{},q.edge+" edge"+(q.changed_percent!=null?" · "+q.changed_percent+"% changed":"")+
      (q.colour_match_percent!=null?" · "+q.colour_match_percent+"% colour match":"")):null,
    q.changed_bounds?h("div",{},"Outside outline · unchanged"):null);
}
export function splitReview(stage,original,draft){
  const slide=h("input",{type:"range",min:0,max:100,value:50,"aria-label":"Original and draft split"});
  const line=h("span",{style:{position:"absolute",top:0,bottom:0,width:"2px",background:"#fff",boxShadow:"0 0 6px #000"}});
  const before=h("img",{src:original,alt:"Original",style:{position:"absolute",inset:0,width:"100%",height:"100%"}});
  const box=h("div",{cls:"dm-media"},h("img",{src:draft,alt:"Draft"}),before,line);
  slide.oninput=()=>{
    before.style.clipPath="inset(0 "+(100-Number(slide.value))+"% 0 0)";
    line.style.left=slide.value+"%";
    if(!box.isConnected)stage.replaceChildren(box);
  };
  return h("div",{cls:"dm-stack"},btn("Compare",{onclick:()=>slide.oninput()}),slide,h("small",{cls:"t-meta"},"Original on the left · draft on the right"));
}

export function dotAvatar(){
  return h("span",{cls:"dm-orb","aria-hidden":"true"},Array.from({length:25},(_,i)=>{
    const a=i*2.39996,r=43*Math.sqrt(i/24);
    return h("i",{style:{left:(50+Math.cos(a)*r)+"%",top:(50+Math.sin(a)*r)+"%",animationDelay:-i*.135+"s"}});
  }));
}
export function dotButton(label,onclick,main=false){
  return h("button",{type:"button",cls:"ads-btn dm-trigger"+(main?" is-main":label?"":" is-quiet"),
    title:label||"Ask Director","aria-label":label||"Ask Director",onclick},
    dotAvatar(),label?h("span",{cls:"ellipsis"},label):null);
}
const valid=v=>v?.file&&v.sha256&&v.status!=="rejected";
export function contactDetails(report){
  if(!report)return null;
  const names={anatomy:"Anatomy",digits:"Fingers",grip:"Grip",prop:"Object",joined:"Joined hands"};
  const status={pass:"Passed",failed:"Problem found",unclear:"Needs review"}[report.status]||"Needs review";
  return h("details",{cls:"dm-contact"},h("summary",{},"Hand check · "+status),
    Object.entries(names).filter(([key])=>report.checks?.[key]).map(([key,title])=>
      h("div",{},h("b",{},title+" · "+report.checks[key]),
        report.observations?.[key]?h("div",{cls:"t-meta"},report.observations[key]):null)));
}
export function markButton(ctx,source,id,v,onDraft){
  return valid(v)?dotButton(source==="clip"?"Dynamic weather":"Circle a problem",
    ()=>editor(ctx,[{source,id,v}],onDraft)):null;
}
export function markPicker(ctx,getNote){
  const {project:p,names}=ctx.S.data;
  const items=[];
  function add(source,id,versions,approved){
    const choices=(versions||[]).filter(valid).sort((a,b)=>(b.n===approved)-(a.n===approved)||b.n-a.n);
    for(const v of choices)items.push({source,id,v,label:(source==="still"?id+" · Still":names?.[id]||id)+" "+v.n+(v.n===approved?" · Approved":"")});
  }
  for(const scene of p.scenes||[])for(const id of scene.shots){
    const still=p.shots[id]?.still;
    add("still",id,still?.versions,still?.approved);
  }
  for(const it of Object.values(p.library||{}))if(it.kind!=="voice")add("library",it.id,it.versions,it.approved);
  const desk=ctx.S.page==="studio"?ctx.S.desk:null;
  const sel=desk?.id||ctx.S.sel?.id;
  const priority=item=>item.id!==sel?0:item.v.n===desk?.version?2:1;
  items.sort((a,b)=>priority(b)-priority(a));
  return items.length?btn("Circle a problem",{icon:"pen",onclick:()=>editor(ctx,items,null,getNote())}):null;
}

export function compact(points){
  if(points.length<=256)return points;
  return Array.from({length:256},(_,i)=>points[Math.round(i*(points.length-1)/255)]);
}

export function guidedRepair(ctx,id,v,report,row){
  if(!valid(v)||!row.points?.length||!row.prompt)return;
  const token={key:report.key,checked:report.checked,index:report.anatomy.indexOf(row)};
  editor(ctx,[{source:"still",id,v}],null,row.prompt,{token,points:row.points,label:row.label});
}

function editor(ctx,items,onDraft,note="",guided=null){
  const {S}=ctx,p=S.data.project,name=S.name,clip=items[0].source==="clip";
  const stamp={name,created:p.created,rev:p.rev};
  let active=items[0],views=[],marks=[guided?.points||null],index=0,drawing=null,busy=false,loaded=false,done=false;
  const status=h("div",{cls:"t-meta dm-status",role:"status"});
  const canvas=h("canvas",{"aria-label":guided?"Proposed local repair area":"Press and drag to outline a detail."});
  const image=h("img",{alt:clip?"First frame of this camera angle":"Image to correct",draggable:"false",
    onload:()=>{
      loaded=true;canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
      if(guided){
        const centre=i=>100*guided.points.reduce((sum,point)=>sum+point[i],0)/guided.points.length;
        media.style.transformOrigin=centre(0)+"% "+centre(1)+"%";
        media.style.transform="scale(5)";
        zoom.textContent="Fit image";
      }
      paint();update();
    },
    onerror:()=>{status.textContent="This picture could not be opened.";loaded=false;update();}});
  const media=h("div",{cls:"dm-media"},image,canvas);
  const stage=h("div",{cls:"dm-stage"},media);
  let aiming=false;
  const zoom=btn("Zoom in",{quiet:true,onclick:()=>{
    if(aiming||media.style.transform)return fit();
    aiming=true;zoom.textContent="Cancel zoom";canvas.style.cursor="zoom-in";
    status.textContent="Click the detail you want to magnify.";
  }});
  function fit(){
    aiming=false;zoom.textContent="Zoom in";media.style.transform="";canvas.style.cursor="";
    if(!done)status.textContent="";
    if(loaded)paint();
  }
  const problem=h("textarea",{rows:4,maxlength:600,"aria-label":"What needs fixing?",
    placeholder:"The father’s hand has four fingers. Show a natural grip around his daughter’s hand."});
  problem.value=note.slice(0,600);
  const change=h("textarea",{rows:4,maxlength:600,"aria-label":"Correction to apply"});
  const observation=h("div",{cls:"t-meta"});
  const proposal=h("div",{cls:"dm-stack",hidden:true},observation,h("label",{},"Correction to apply",change));
  const role=h("select",{"aria-label":"Tracked subject"},h("option",{value:"umbrella"},"Open umbrella"),h("option",{value:"person"},"Person"));
  const amount=h("input",{type:"range",min:0,max:100,value:52,"aria-label":"Rain intensity"});
  const value=h("output",{},"52%");
  amount.oninput=()=>{value.textContent=amount.value+"%";};
  const description=h("div",{cls:"t-meta"});
  (role.onchange=()=>{description.textContent=role.value==="umbrella"?
    "Outline the open canopy. Rain stops at its edge and shade follows beneath it.":
    "Outline one person. Rain passes behind them. A contact shadow and wet reflection follow visible feet.";})();
  const clear=btn("Clear outline",{quiet:true,onclick:()=>{marks[index]=null;drawing=null;reset();paint();update();}});
  const narrow=h("input",{type:"checkbox",checked:true});
  const narrowLabel=h("label",{cls:"dm-narrow"},narrow,"Automatically isolate a small detail");
  let pinning=false,pinStart=null,radius=0,focus=null,tint=null;
  const caption=h("div",{cls:"dm-detail t-meta",hidden:true});
  const pin=btn("Pin detail",{quiet:true,onclick:()=>{
    if(focus){setFocus(null);status.textContent="Using your original outline.";update();return;}
    pinning=!pinning;aiming=false;zoom.textContent=media.style.transform?"Fit image":"Zoom in";
    canvas.style.cursor="";
    status.textContent=pinning?"Click a detail inside the outline, or drag from its centre to limit the radius.":"";
    update();
  }});
  function setFocus(value){
    focus=value;tint=null;pinning=false;pinStart=null;radius=0;
    caption.hidden=!focus;
    if(focus){
      caption.textContent=focus.label+" · "+Math.max(1,Math.round(100*focus.pixels/focus.outlined))+"% of outline · Amber area only";
      const layer=new Image();
      layer.onload=()=>{if(focus===value){tint=layer;if(loaded)paint();}};
      layer.src="data:image/png;base64,"+focus.overlay;
    }
    if(loaded)paint();
  }
  const angles=h("div",{cls:"dm-angles"});
  const select=h("select",{"aria-label":"Picture to mark",onchange:()=>{
    active=items[+select.value];marks=[null];reset();show(ctx.media(active.v.file));
  }},items.map((it,i)=>h("option",{value:i},it.label||it.id)));
  const inspect=btn("Ask Director",{onclick:()=>submit("inspect")});
  const audit=btn("Check quality",{onclick:()=>submit("quality")});
  const edge=h("select",{"aria-label":"Required frame edge",onchange:()=>{reset(true);update();}},
    h("option",{value:""},"No required edge"),...["top","bottom","left","right"].map(x=>h("option",{value:x},"Extend to "+x+" edge")));
  const mode=h("select",{"aria-label":"Repair mode",onchange:update},
    guided?null:h("option",{value:0},"Single edit"),
    ...[1,2,3].map(n=>h("option",{value:n},"Auto repair · "+(n===1?"1 render":"up to "+n+" renders"))));
  const help=h("small",{cls:"t-meta",hidden:true},guided?"Checks the planned anatomical correction.":"Checks the full frame, seams and anatomy. Select an edge only when the material should reach it. At most one draft is saved.");
  if(guided){mode.value="1";problem.readOnly=true;}
  const history=h("div",{cls:"dm-log",hidden:true});
  const create=btn(clip?"Make draft take":"Make draft image",{main:true,onclick:()=>submit(clip?"weather":+mode.value?"auto":"edit")});
  let token=null;
  const stop=btn("Stop repair",{onclick:async()=>{
    stop.disabled=true;
    try{
      const {job}=await ctx.post("/ads/api/director/mark/stop",{name,created:p.created,token});
      if(token===job.token)status.textContent=job.message;
    }catch(error){if(token){status.textContent=error.message;stop.disabled=false;}}
  }});
  stop.hidden=true;
  const close=btn("Close",{onclick:()=>modal.remove()});
  const idLine=h("div",{cls:"dm-id"});
  const match=h("input",{type:"checkbox",onchange:()=>{reset(true);update();}});
  const matchLabel=h("label",{hidden:true},match," Match this shot’s approved still");
  function approvedRef(){
    if(guided||active.source!=="still")return null;
    const still=p.shots?.[active.id]?.still;
    return still?.versions?.find(v=>v.n===still.approved&&v.n!==active.v.n&&v.status==="approved"&&v.sha256);
  }
  const tools=h("div",{cls:"dm-stack"},h("div",{cls:"dm-lead"},dotAvatar(),idLine),
    items.length>1?select:null,matchLabel,
    clip?[angles,h("label",{},"Follow",role),description,
      h("label",{},h("span",{},"Rain intensity · ",value),amount),
      h("div",{cls:"t-meta"},"Mark each angle you want to treat. Unmarked angles keep their original look.")]:
      [h("div",{cls:"t-meta"},guided?"Check the highlighted area before starting. To change it, close this window and use Circle a problem.":"Draw around one detail. Ask the local Director to inspect it, or type the correction yourself."),
       h("label",{},guided?"Planned correction":"What needs fixing?",problem),guided?null:h("div",{cls:"dm-row"},inspect,audit),proposal,h("label",{},"Repair mode",mode),guided?null:h("label",{},"Quality check · frame edge",edge),guided?null:narrowLabel,help,history],
    h("div",{cls:"dm-row"},zoom,clip||guided?null:pin,guided?null:clear,guided?null:btn("Select centre",{quiet:true,onclick:()=>{
      marks[index]=[[.3,.3],[.7,.3],[.7,.7],[.3,.7]];reset();paint();update();
    }})),caption,h("div",{cls:"t-meta"},clip?"SAM 2 · Local tracking · Original audio":"Ideogram · Only pixels inside the outline can change"));
  const body=h("div",{cls:"dm-editor"},stage,tools);
  const modal=ctx.dialog(guided?"Repair · "+guided.label:clip?"Dynamic weather":"Circle a problem",body,[status,stop,close,create],{stay:true});
  modal.setAttribute("data-keep","");
  function reset(keepPin=false){
    if(!keepPin)setFocus(null);
    history.hidden=true;history.replaceChildren();
    proposal.hidden=true;change.value="";status.textContent="";
  }
  function show(src){
    edge.value="";match.checked=false;matchLabel.hidden=!approvedRef();
    loaded=false;drawing=null;fit();
    idLine.textContent=active.id+"  /  "+(clip?"Take ":"Version ")+active.v.n;
    image.src=src;update();
  }
  function update(){
    if(done)return;
    const locked=busy||!loaded;
    for(const el of tools.querySelectorAll("input,textarea,select,button"))el.disabled=busy;
    zoom.disabled=locked||pinning;
    clear.disabled=locked||!marks[index];
    inspect.disabled=locked||!marks[index]||!problem.value.trim()||drawing!==null;
    if(!clip){
      pin.textContent=focus?"Remove pin":pinning?"Cancel pin":"Pin detail";
      pin.disabled=locked||!marks[0]||drawing!==null;
      inspect.disabled=inspect.disabled||pinning;
      audit.disabled=locked||!marks[0]||pinning||drawing!==null;
      narrowLabel.hidden=!+mode.value||!!focus||!!edge.value;
      help.hidden=!+mode.value;
      create.textContent=+mode.value?"Start auto repair":"Make draft image";
    }
    create.disabled=locked||pinning||drawing!==null||(clip?!marks.some(Boolean):!marks[index]||!(proposal.hidden?problem:change).value.trim());
    body.setAttribute("aria-busy",String(busy));
    for(const [i,el] of [...angles.children].entries()){
      el.setAttribute("aria-pressed",String(index===i));
      el.textContent="Angle "+(i+1)+(marks[i]?" ✓":"");
    }
  }
  function paint(){
    const c=canvas.getContext("2d"),w=canvas.width,h=canvas.height;
    c.clearRect(0,0,w,h);
    const points=marks[index];if(!points?.length)return;
    c.beginPath();
    for(const [x,y] of points)c.lineTo(x*w,y*h);
    c.closePath();
    c.fillStyle=focus?"rgba(31,229,205,.035)":"rgba(31,229,205,.14)";c.fill();
    c.strokeStyle="#092637";c.lineWidth=Math.max(1,w/Math.max(1,canvas.getBoundingClientRect().width)*4);c.stroke();
    c.lineWidth*=.52;c.strokeStyle="#4fffe3";c.stroke();
    if(tint){
      const [x,y,r,d]=focus.bounds;
      c.imageSmoothingEnabled=false;c.drawImage(tint,x,y,r-x,d-y);
    }
    if(pinStart){
      c.beginPath();c.arc(pinStart[0]*w,pinStart[1]*h,Math.max(3,radius*Math.max(w,h)),0,Math.PI*2);
      c.strokeStyle="#ffba54";c.stroke();
    }
  }
  function point(e){
    const r=canvas.getBoundingClientRect(),unit=n=>Math.min(1,Math.max(0,n));
    return [unit((e.clientX-r.left)/r.width),unit((e.clientY-r.top)/r.height)];
  }
  canvas.onpointerdown=e=>{
    if(!loaded||busy||done||drawing!==null||e.button!==0)return;
    if(aiming){
      e.preventDefault();
      const [x,y]=point(e);
      media.style.transformOrigin=(x*100)+"% "+(y*100)+"%";
      media.style.transform="scale(3)";
      aiming=false;zoom.textContent="Fit image";canvas.style.cursor="";
      status.textContent="3× detail view · Draw around the problem.";paint();return;
    }
    if(guided)return;
    e.preventDefault();canvas.setPointerCapture(e.pointerId);drawing=e.pointerId;
    if(pinning){pinStart=point(e);radius=0;paint();update();return;}
    marks[index]=[point(e)];reset();paint();update();
  };
  canvas.onpointermove=e=>{
    if(drawing!==e.pointerId)return;
    if(pinStart){
      const [x,y]=point(e),w=canvas.width,h=canvas.height;
      radius=Math.min(1,Math.hypot((x-pinStart[0])*w,(y-pinStart[1])*h)/Math.max(w,h));
      paint();return;
    }
    const a=point(e),pts=marks[index],b=pts.at(-1);
    if(Math.hypot(a[0]-b[0],a[1]-b[1])>.002){pts.push(a);paint();}
  };
  canvas.onpointerup=e=>{
    if(drawing!==e.pointerId)return;
    if(pinStart){
      const data={...request("pin"),points:marks[0],pin:pinStart,
        radius:radius*Math.max(canvas.width,canvas.height)>=5?radius:0};
      drawing=null;pinning=false;pinStart=null;
      busy=true;update();paint();status.textContent="Isolating the detail with SAM 2…";
      ctx.post("/ads/api/director/mark",data).then(result=>{
        if(!modal.isConnected)return;
        setFocus(result.focus);status.textContent="Check the amber selection before rendering.";
      }).catch(error=>{status.textContent=error.message;})
        .finally(()=>{busy=false;update();});
      return;
    }
    const pts=marks[index];pts.push(point(e));drawing=null;
    if(pts.length<4){
      marks[index]=null;status.textContent="Press and drag around a detail.";
    }else marks[index]=compact(pts);
    paint();update();
  };
  canvas.onlostpointercapture=()=>{if(drawing!==null){drawing=null;if(pinStart)pinStart=null;else marks[index]=null;paint();update();}};
  problem.oninput=()=>{reset(true);update();};change.oninput=update;
  function request(op){
    const {source,id,v}=active;
    return {op,...stamp,source,id,n:v.n,sha:v.sha256};
  }
  function angle(i){
    index=i;show("data:image/jpeg;base64,"+views[i].frame);
  }
  function showAttempts(job){
    if(history.dataset.job===job.token&&history.children.length===job.attempts.length)return;
    history.dataset.job=job.token;
    const labels={fixed:"Checks passed",failed:"Discarded",retry:"Needs another edit",improved:"Partial improvement",unsure:"Uncertain",wider:"Wider outline needed"};
    history.hidden=!job.attempts.length;
    history.replaceChildren(...job.attempts.map(row=>h("div",{},
      h("strong",{},"Attempt "+row.number+" · "+labels[row.verdict]+(job.selected===row.number?" · Selected":"")),
      h("div",{cls:"t-meta"},row.evidence),
      qualityDetails(row.quality),
      row.second_check?h("div",{cls:"t-meta"},"Second check · "+row.second_check):null,
      contactDetails(row.contact))));
    if(job.routes?.length)history.append(h("div",{cls:"t-meta"},"Reviewed by "+[...new Set(job.routes.map(x=>x.model))].join(" · ")));
  }
  async function follow(job){
    token=job.token;
    const query=new URLSearchParams({name,created:p.created,token});
    let failures=0;
    while(job.status==="running"){
      if(S.name!==name||S.data?.project?.created!==p.created)return null;
      create.hidden=true;stop.hidden=false;stop.disabled=job.stopping;
      if(job.focus&&!focus)setFocus(job.focus);
      status.textContent=job.message;showAttempts(job);
      await new Promise(resolve=>setTimeout(resolve,1200));
      try{
        job=(await ctx.get("/ads/api/director/mark/status?"+query)).job;
        failures=0;
      }catch(error){
        if(++failures>=4)throw new Error("Connection interrupted. Reopen this image to check the repair.");
        continue;
      }
      if(!job)throw new Error("Repair status unavailable. Check the latest drafts before retrying.");
    }
    showAttempts(job);status.textContent=job.message;
    if(job.focus&&!focus)setFocus(job.focus);
    if(!job.draft){
      if(focus&&!focus.token)setFocus(null);
      if(!modal.isConnected&&S.name===name)ctx.toast(job.message);
      return null;
    }
    return {...job.draft,job};
  }
  async function submit(op,resume=null){
    if(busy)return;
    const req=request(op);
    if(match.checked&&approvedRef()&&["edit","auto","quality"].includes(op))req.match_approved=approvedRef().sha256;
    if(!guided&&(op==="auto"||op==="quality"))Object.assign(req,{quality:true,edge:edge.value||""});
    if(op==="weather")Object.assign(req,{role:role.value,amount:+amount.value/100,starts:views.map(v=>v.start),marks});
    if(!clip)Object.assign(req,{message:(op==="inspect"||proposal.hidden?problem:change).value.trim(),points:marks[0]});
    if(op==="edit"||op==="weather")req.confirm="DRAFT";
    if(focus?.token)req.focus=focus.token;
    if(op==="auto")Object.assign(req,{confirm:"AUTO_DRAFT",problem:problem.value.trim(),limit:+mode.value,precision:narrow.checked});
    if(guided)req.guided=guided.token;
    busy=true;update();
    status.textContent=({auto:"Starting local review…",inspect:"Inspecting the image and close-up…",edit:"Making a separate image draft…",frame:"Finding camera angles…",weather:"Tracking and rendering. You can close this window while it runs."})[op];
    if(op==="quality")status.textContent="Checking the full frame without rendering…";
    try{
      const reply=resume||await ctx.post("/ads/api/director/mark",req);
      const data=op==="auto"?await follow(reply.job):reply;
      if(!data)return;
      if(S.name!==name||S.data?.project?.created!==p.created)return;
      if(op==="quality"){
        history.hidden=false;history.replaceChildren(qualityDetails(data.quality));
        status.textContent=data.quality.defect||data.quality.evidence||"Check this image manually.";
      }else if(op==="inspect"){
        observation.textContent=(data.route?data.route.model+" · "+data.route.seconds+" s · ":"")+data.observation;
        // A request for a larger area can contain a diagnosis instead of an edit.
        // Keep it out of the generation prompt until the user decides what can fit.
        change.value=data.widen?"":data.change;
        change.placeholder=data.widen?"Draw a wider outline or enter a smaller edit that fits here.":"";
        proposal.hidden=false;
        status.textContent=data.widen?"The fix may extend outside this outline. Draw a wider one and ask again, or enter a smaller correction.":data.model+" · Review the correction before rendering.";
        change.focus();
      }else if(op==="frame"){
        views=data.views;marks=views.map(()=>null);
        for(const [i,v] of views.entries())angles.append(btn("Angle "+(i+1),{title:"Frame "+(v.start+1),onclick:()=>angle(i)}));
        status.textContent=data.frames+" frames · "+views.length+" camera angle"+(views.length===1?"":"s");angle(0);
      }else{
        done=true;create.remove();
        const text=clip?"Draft take "+data.n+" · Tracked "+data.tracked+" of "+data.selected+" selected frames":
          "Draft image "+data.n+(data.job?.status==="review"?" · Needs review":" · Original preserved");
        status.textContent=data.job?.message||text;
        if(modal.isConnected){
          const result=clip?h("video",{src:ctx.media(data.file),controls:true,playsinline:true}):h("img",{src:ctx.media(data.file),alt:"Corrected draft"});
          stage.replaceChildren(result);
          tools.replaceChildren(dotAvatar(),h("strong",{},text),h("div",{cls:"t-meta"},"Review the draft before approving it. Your current choice is unchanged."),history,caption,
            btn("Original",{onclick:()=>{stage.replaceChildren(clip?h("video",{src:ctx.media(active.v.file),controls:true}):h("img",{src:ctx.media(active.v.file),alt:"Original"}));}}),
            btn("Draft",{onclick:()=>stage.replaceChildren(result)}));
          if(!clip)tools.append(splitReview(stage,ctx.media(active.v.file),ctx.media(data.file)));
          if(focus)tools.append(btn("Show edit area",{onclick:()=>{stage.replaceChildren(media);fit();}}));
          body.setAttribute("aria-busy","false");
          onDraft?.(data.n);
        }
        await ctx.reload();if(!modal.isConnected)ctx.toast(text);
      }
    }catch(error){
      status.textContent=error.message;
      if(!modal.isConnected)ctx.toast(error.message,"bad");
    }finally{if(!done&&focus&&!focus.token)setFocus(null);token=null;stop.hidden=true;create.hidden=false;busy=false;update();}
  }
  if(clip)submit("frame");else{
    show(ctx.media(active.v.file));
    const query=new URLSearchParams({name,created:p.created});
    ctx.get("/ads/api/director/mark/status?"+query).then(({job})=>{
      if(!modal.isConnected||busy||done||!job||job.status!=="running"||marks[0])return;
      const i=items.findIndex(it=>it.id===job.id&&it.source===job.source&&it.v.sha256===job.sha&&it.v.n===job.n);
      if(i<0)return;
      select.value=String(i);active=items[i];show(ctx.media(active.v.file));
      marks[0]=job.points;mode.value=String(job.limit);submit("auto",{job});
    }).catch(()=>{});
  }
}
