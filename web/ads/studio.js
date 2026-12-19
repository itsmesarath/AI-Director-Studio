import {h, icon, btn, seconds, pill, compare as wipe} from "./ui.js";
import {editShot, openStill, openClip} from "./shot.js";
import {checkFilm,checkFrame,evidence,repairDraft,reviewFilm} from "./continuity_pass.js";
import {forecast} from "./predictive.js";
import {visualLearning} from "./learning.js";
import {qualityLoop} from "./quality_loop.js";
import {cinema as cinematicDirection} from "./cinema.js";
import {filmDirection} from "./cinematography.js";
import {rehearsal} from "./previz.js";
import {choreography} from "./choreography.js";
import {performanceDirection} from "./performance.js";
import {directFilm} from "./emotion.js";
import {produceFilm} from "./produce.js";
import {sceneReview,repairReferences} from "./scene_review.js";
import {reviewCard} from "./auto_review.js";

const pad = n => String(n).padStart(2, "0");
const order = p => p.scenes.flatMap(sc => sc.shots).filter(id => p.shots[id]);
import {markButton} from "./director_mark.js";
const picture = sh => sh.still.versions.find(v => v.n === sh.still.approved) || sh.still.versions.at(-1);
const div = (cls,...nodes) => h("div",{cls},...nodes);
const label = text => h("span",{cls:"ds-label"},text);
const action = (title,fn,cls,...kids) => h("button",{type:"button",cls,title,"aria-label":title,onclick:fn},...kids);

// Keep preview time in the film's own seconds, including fractional shots.
export function timings(shots) {
  let total=0;
  const cuts=shots.map(sh=>{
    const start=total;
    total+=Math.max(.01, Number(sh.length_s)||0);
    return {start,end:total,id:sh.id};
  });
  return {cuts,total};
}
const clock = t => pad(Math.floor(t/60))+":"+pad(Math.floor(t%60));
const selectShot = (d,id) => Object.assign(d,{id,version:null,compare:null,tab:"direction",offset:0,playing:false});
function choose(ctx,id,animate=true) {
  const d=ctx.S.desk;
  if (!id) return;
  if(animate && d.id!==id) d.move=order(ctx.S.data.project).indexOf(id)>order(ctx.S.data.project).indexOf(d.id)?1:-1;
  selectShot(d,id);
  ctx.renderWork();
}
export function stepFrame(ctx,dir) {
  const ids=order(ctx.S.data.project);
  choose(ctx,ids[ids.indexOf(ctx.S.desk.id)+dir],false);
}

export function continuityReview(ctx,scene=false) {
  (scene===true?sceneReview:reviewFilm)(ctx,(id,idea,version)=>openReviewedShot(ctx,id,idea,version));
}

export function openReviewedShot(ctx,id,idea,version) {
  const {S}=ctx;
  S.page="studio";S.review=null;
  selectShot(S.desk,id);
  if(version) S.desk.version=version;
  if(idea){
    S.desk.edits||={};
    const key=id+"-"+version, old=S.desk.edits[key];
    if(old?.text?.trim()||old?.refs?.length) ctx.toast("Kept your existing edit for "+id+".","info");
    else S.desk.edits[key]=idea;
    S.desk.tab="edit";
  }
  Object.assign(S.desk,{zoom:false,panel:true,viewer:true});
  ctx.render();
}

export function findShot(ctx) {
  const {S,media}=ctx, p=S.data.project, d=S.desk;
  S.menu=false; S.drawer=false;
  if(d.playing || S.root.querySelector(".ads-main > .ads-menu,.ads-main > .ads-drawer")) {d.playing=false;ctx.render();}
  const results=div("ds-results");
  const field=h("input",{type:"search","aria-label":"Search the film",placeholder:"Shot, scene, character or prop…",oninput:()=>list(),
    onkeydown:e=>{if(e.key==="Enter") results.querySelector("button")?.click();}});
  const filter=h("select",{"aria-label":"Still status",onchange:()=>list()},
    ["All shots","Draft","Approved","Missing"].map(t=>h("option",{},t)));
  const modal=ctx.dialog("Jump to shot",div("ds-search",div("ds-line",field,filter),results),
    [btn("Close",{onclick:()=>modal.remove()})]);
  function list() {
    const q=field.value.trim().toLowerCase();
    results.replaceChildren();
    p.scenes.forEach((sc,i)=>{
      const scene="Scene "+pad(i+1)+"   ·   "+(sc.title||ctx.where(sc));
      const rows=sc.shots.map(id=>{
        const sh=p.shots[id]; if(!sh) return null;
        const v=picture(sh),state=sh.still.approved?"Approved":v?"Draft":"Missing";
        const terms=[scene,ctx.where(sc),id,sh.title,sh.opens,...(S.data.connections?.[id]||[]).map(r=>r.name)];
        if(!terms.join(" ").toLowerCase().includes(q) || (filter.selectedIndex && state!==filter.value)) return null;
        const row=action(id+" "+sh.title,()=>{
          modal.remove(); S.page="studio"; S.review=null; d.zoom=false;
          selectShot(d,id);ctx.render();
        },"ds-result",v?h("img",{src:media(v.file,120),loading:"lazy",alt:""}):icon("image"),label(id),
          h("b",{},sh.title||id),div("ds-grow"),h("small",{},state),label(seconds(sh.length_s)));
        row.setAttribute("aria-current",String(id===d.id));return row;
      }).filter(Boolean);
      if(rows.length) results.append(label(scene),...rows);
    });
    if(!results.childElementCount) results.append(div("ds-empty","No matching shots"));
  }
  list();
  const here=results.querySelector("[aria-current=true]");
  if(here) results.scrollTop=here.offsetTop-results.offsetTop-46;
}

export function studioView(ctx) {
  const {S,media,post,toast}=ctx, p=S.data.project, d=S.desk, ids=order(p);
  if(!ids.length) return div("ds-empty",h("h1",{},"Start with a story"),
    btn("Open Story",{main:true,onclick:()=>ctx.setTab("story")}));
  if(!ids.includes(d.id)) d.id=ids.find(i=>!p.shots[i].still.approved) || ids[0];
  const sid=d.id, sh=p.shots[sid], idx=ids.indexOf(sid), vs=sh.still.versions;
  const v=vs.find(v=>v.n===d.version) || picture(sh);
  const gallery=S.design==="gallery";
  const cinema=["spotlight","nocturne"].includes(S.design);
  const wall=gallery && !d.viewer && !d.zoom && !d.compare && !d.playing && d.tab!=="edit";
  const showPanel=cinema && (d.panel || d.tab==="edit");
  if(v?.file && ["spotlight","aurora"].includes(S.design))
    S.root.style.setProperty("--art",'url("'+media(v.file,192)+'")');
  else S.root.style.removeProperty?.("--art");
  const scene=p.scenes.find(sc=>sc.shots.includes(sid)), cut=sh.cuts?.[0] || {};
  const links=S.data.connections?.[sid] || [], busy=S.runs.some(run=>["queued","running"].includes(run.status));
  const frameCheck=checkFrame(S.data,sid,v);
  const flagged=new Set(checkFilm(S.data).filter(f=>f.warnings.length).map(f=>f.id));
  if(frameCheck.warnings.length) flagged.add(sid);else flagged.delete(sid);
  const redraw=()=>{d.playing=false;ctx.renderWork();};
  const {cuts,total}=timings(ids.map(i=>p.shots[i]));
  const current=cuts[idx];
  d.offset=Math.min(d.offset||0,current.end-current.start);
  const old=S.root.querySelector(".ds-room");
  const oldReel=old?.querySelector(".ds-reel");
  const left=oldReel?.scrollLeft||0;
  const top=oldReel?.scrollTop||0;
  const refTop=old?.querySelector(".ds-castboard")?.scrollTop||0;
  if(!old || S.menu || S.drawer || S.root.querySelector(".ads-dialog-bg")) d.playing=false;
  const image=(file,alt,w)=>file ? h("img",{src:media(file,w),alt,decoding:"async"}) : icon("image",22);
  const choices=new Map();
  frameCheck.rows.forEach(r=>{
    const status={used:"Used",changed:"Changed",missing:"Not recorded",unknown:"Unverified",context:"Context"}[r.status];
    if(r.file) choices.set(r.id,{...r,sub:(status||r.role)+" · v"+r.n});
    if(r.source) choices.set("shot:"+r.source.id,{...r.source,name:r.source.id+" · "+p.shots[r.source.id].title,sub:"Approved still"});
  });
  const editKey=sid+"-"+v?.n;
  for(const r of repairReferences(p,sid,links)){
    if(r.pin)choices.set(r.id,{...r,sub:"Continuity pin · v"+r.n});
  }
  d.edits ||= {};
  const draft=d.edits[editKey] ||= {text:"",refs:[],detail:false};
  const prepare=idea=>{
    if(!draft.text.trim() && !draft.refs.length) Object.assign(draft,idea);
    else toast("Kept your existing edit for "+sid+".","info");
    d.tab="edit";d.swap=true;d.viewer=true;d.panel=true;redraw();
  };
  const goBoard=()=>ctx.goTo({kind:"shot",id:sid});
  const generate=async(clip=false)=>{
    goBoard();
    if(clip) await openClip(ctx,sh); else await openStill(ctx,sh);
    S.root.querySelector(".ads-inspector .ads-make")?.scrollIntoView({block:"start"});
  };
  const submit=async e=>{
    const button=e.currentTarget;
    if(!draft.text.trim()) {toast("Describe the change first.","bad");return;}
    if(draft.refs.some(key=>!choices.has(key))) {toast("A selected reference changed. Clear the selection and choose its replacement.","bad");return;}
    if(button.disabled || d.pending) return;
    button.disabled=true;d.pending=true;
    try {
      await post("/ads/api/shot/revision_run",{name:S.name,created:p.created,rev:p.rev,id:sid,n:v.n,
        sha256:v.sha256,refs:draft.refs,detail_refs:!!draft.detail,change:draft.text.trim(),confirm:"GENERATE"});
      if(d.id===sid && d.tab==="edit") {d.version=null;d.compare=null;d.tab="direction";} delete d.edits[editKey];
      toast("Editing "+sid+" as a new draft"); ctx.watchRuns();
    } catch(err){toast(err.message,"bad");}
    finally{d.pending=false;button.disabled=false;if(S.page==="studio"&&d===S.desk) redraw();}
  };
  const approval=async e=>{
    e.currentTarget.disabled=true;
    try{await post("/ads/api/shot/still_approve",{name:S.name,id:sid,n:v.n}); await ctx.reload();toast(sid+" approved");}
    catch(err){toast(err.message,"bad");redraw();}
  };
  const approved=v && v.n===sh.still.approved;
  const take=(x,key)=>action("Compare "+x.name,()=>{
    d.compare={...x,key};d.zoom=false; redraw();
  },"ds-ref",div("ds-art",image(x.file,"",240),icon("split",16)),
    div("ds-info",h("b",{},x.name),h("small",{},x.sub)));
  const switching=vs.length>1 ? h("select",{"aria-label":"Displayed version",onchange:e=>{
    d.version=Number(e.target.value);d.compare=null;redraw();}},vs.map(x=>h("option",{value:x.n,selected:x.n===v.n},"Version "+x.n))) : null;
  const compare=d.compare, previous=vs.find(x=>x.n===v?.provenance?.revision?.parent) || vs[vs.indexOf(v)-1] || vs.find(x=>x!==v);
  const sceneName=scene.title||ctx.where(scene);
  const sceneId=pad(p.scenes.indexOf(scene)+1);
  const ratio=v?.width/v?.height || (p.aspect==="16:9"?16/9:9/16);
  const frame=(file,text)=>div("ds-frame",image(file,text,1440),compare?label(text):null);
  const peer=(dir)=>{
    const id=ids[idx+dir], shot=p.shots[id], thumb=shot&&picture(shot);
    if(!shot || d.zoom || compare || ratio>1 || d.playing) return div("ds-gap");
    return action((dir<0?"Previous":"Next")+" · "+shot.title,()=>choose(ctx,id),"ds-peer",
      div("ds-peer-art",image(thumb?.file,"",480)),
      div("ds-caption",label((dir<0?"PREV":"NEXT")+"   /   "+id),h("b",{},shot.title||id)));
  };
  const showWipe=compare && compare.wipe && v;
  const preview=showWipe?wipe(media(compare.file,1440),media(v.file,1440),sid):
    v?frame(v.file,sid+" · Version "+v.n):div("ds-empty",icon("image",32),h("b",{},"No still yet"),
      btn("Plan still",{main:true,onclick:()=>generate()}));
  if(showWipe){
    preview.querySelector(".left").textContent=compare.name;
    preview.querySelector(".right").textContent="Version "+v.n;
    preview.style.setProperty("--ratio",ratio);
  }
  const canvas=h("section",{cls:"ds-monitor"+(compare?" comparing":"")+(showWipe?" wiping":"")+
    (ratio>1 || d.playing || d.zoom?" single":""),"aria-label":"Frame viewer"},
    div("ds-toolbar",
      gallery && !d.zoom ? btn("",{title:"Back to gallery",icon:"grid",onclick:()=>{
        d.viewer=false;d.compare=null;d.tab="direction";redraw();
      }}):null,
      action("Browse scenes",()=>findShot(ctx),"ds-scene",icon("layers",18),label("Scene "+sceneId),
        h("b",{},sceneName),icon("down",15)),
      div("ds-grow"),switching,
      compare?[compare.version?btn(showWipe?"Side by side":"Wipe",{icon:"split",onclick:()=>{compare.wipe=!compare.wipe;redraw();}}):null,
        btn("",{title:"Close comparison",icon:"x",onclick:()=>{d.compare=null;redraw();}})]:
        previous?btn("Compare",{icon:"split",quiet:true,onclick:()=>{d.compare={file:previous.file,name:"Version "+previous.n,version:true,wipe:true};redraw();}}):null,
      cinema && !d.zoom ? btn("",{title:showPanel?"Hide shot inspector":"Show shot inspector",icon:"panel",onclick:()=>{
        d.panel=!showPanel;if(!d.panel) d.tab="direction";redraw();
      }}):null,
      v?btn("",{icon:d.zoom?"x":"focus",quiet:true,title:d.zoom?"Restore panels":"Focus on frame",onclick:()=>{d.zoom=!d.zoom;redraw();}}):null),
    div("ds-screen",compare?(showWipe?null:frame(compare.file,compare.name)):peer(-1),preview,compare?null:peer(1)),
    div("ds-foot",label(v?.width?v.width+" × "+v.height:p.aspect),
      div("ds-details",label(sid),h("b",{},sh.title||sid)),
      label((cut.size||"SHOT")+"   /   "+seconds(sh.length_s))));
  const editMode=d.tab==="edit" && v;
  const suggestion=editMode && repairDraft(frameCheck);
  const form=editMode?div("ds-form",label("IDEOGRAM 4.6 DEV  /  SOURCE V"+v.n),
    btn("Spatial edit",{icon:"focus",onclick:()=>qualityLoop(ctx,sh,v,(id,n)=>openReviewedShot(ctx,id,null,n),"spatial",{change:draft.text,reference:draft.refs[0]})}),
    markButton(ctx,"still",sid,v,n=>{d.version=n;d.tab="direction";}),
    suggestion?btn("Prepare continuity edit",{icon:"layers",onclick:()=>prepare(suggestion)}):null,
    h("label",{for:"ds-change"},"What should change?"),
    h("textarea",{id:"ds-change",rows:5,maxlength:1600,placeholder:"Describe one change and where it belongs in the frame.",oninput:e=>draft.text=e.target.value},draft.text),
    h("small",{},"The selected still is image 1. Everything outside the requested change should stay the same."),
    div("ds-line",h("h3",{},"Reference images"),label(draft.refs.length+" / 3")),
    draft.refs.length?btn("Clear references",{quiet:true,onclick:()=>{draft.refs=[];draft.detail=false;redraw();}}):null,
    links.some(r=>r.crop)?h("label",{cls:"cr-detail"},
      h("input",{type:"checkbox",checked:draft.detail,onchange:e=>{draft.detail=e.target.checked;redraw();}}),
      "Use detail crops for selected references"):null,
    [...choices].map(([key,x])=>h("label",{cls:"ds-ref"},
      draft.detail && draft.refs.includes(key) && x.crop ? h("img",{cls:"cr-crop",alt:x.crop.replace("_"," "),
        src:"/ads/api/shot/detail_preview?"+new URLSearchParams({name:S.name,id:sid,item:key,sha:x.sha})}) : image(x.file,"",120),
      div("ds-info",h("b",{},x.name),h("small",{},draft.refs.includes(key)?"Image "+(draft.refs.indexOf(key)+2)+(draft.detail&&x.crop?" · "+x.crop.replace("_"," "):""):x.sub)),
      h("input",{type:"checkbox",checked:draft.refs.includes(key),disabled:!draft.refs.includes(key)&&draft.refs.length>=3,
        onchange:e=>{draft.refs=e.target.checked?[...draft.refs,key]:draft.refs.filter(y=>y!==key);redraw();}}))),
    h("small",{},"Edits are saved as new drafts. Your source and approvals stay intact.")):null;
  const actual=v?.provenance;
  const missing=links.filter(r=>!r.file);
  const castboard=["dossier","tide"].includes(S.design) && choices.size ?
    h("aside",{cls:"ds-castboard","aria-label":"Linked references"},
      h("h2",{},"Linked references"),[...choices].map(([key,x])=>take(x,key))) : null;
  const inspect=h("aside",{cls:"ds-inspect","aria-label":"Shot inspector"},
    div("ds-heading",div("ds-line",label("SHOT   /   "+sid),pill(approved?"approved":v?"draft":"missing")),
      h("h1",{},sh.title||sid)),
    div("ds-mode",["Direction","Edit image"].map((t,n)=>h("button",{type:"button",disabled:n===1&&!v,
      "aria-pressed":String(!!editMode===!!n),onclick:()=>{d.swap=(d.tab==="edit")!==!!n;d.tab=n?"edit":"direction";redraw();}},icon(n?"pen":"sliders"),t))),
    div("ds-scroller"+(d.swap?" swap":""),form||div("ds-direction",
      markButton(ctx,"still",sid,v,n=>{d.version=n;}),
      btn("Optimize with Ideogram",{icon:"sliders",onclick:()=>qualityLoop(ctx,sh,v,(id,n)=>openReviewedShot(ctx,id,null,n),"optimize")}),
      div("ed-launch",btn("Direct with AI",{icon:"focus",main:true,onclick:()=>directFilm(ctx,sh.id)}),
        btn(S.data.production?.status==="running"?"View production":"Produce film",{icon:"film",onclick:()=>produceFilm(ctx)})),
      h("details",{cls:"ed-advanced",open:d.advanced,ontoggle:e=>{if(e.target.isConnected)d.advanced=e.target.open;}},
        h("summary",{},"Advanced tools"),
        div("ed-tools",label("PERFORMANCE"),
          btn("AI performance direction",{icon:"focus",onclick:()=>performanceDirection(ctx,sh.id)}),
          btn("Intelligent shot choreography",{icon:"focus",onclick:()=>choreography(ctx,sh.id)}),
          label("CAMERA & STAGING"),
          btn("Autonomous cinematography",{icon:"layers",onclick:()=>filmDirection(ctx,sh.id)}),
          btn("Intelligent previsualization",{icon:"film",onclick:()=>rehearsal(ctx)}),
          btn("Cinematic intelligence",{icon:"film",onclick:()=>cinematicDirection(ctx,sh,id=>openReviewedShot(ctx,id))}),
          label("CONTINUITY & REVIEW"),
          btn("Image director",{icon:"focus",onclick:()=>qualityLoop(ctx,sh,v,(id,n)=>openReviewedShot(ctx,id,null,n))}),
          btn("Autonomous continuity director",{icon:"layers",onclick:()=>forecast(ctx,sh.id,id=>openReviewedShot(ctx,id),true)}),
          btn("Visual continuity learning",{icon:"focus",onclick:()=>visualLearning(ctx,sid,v,(id,n)=>openReviewedShot(ctx,id,null,n))}),
          btn("Predictive continuity",{icon:"layers",onclick:()=>forecast(ctx,sh.id,id=>openReviewedShot(ctx,id))}),
          btn("Review scene",{icon:"film",onclick:()=>continuityReview(ctx,true)}))),
      !d.playing?reviewCard(ctx,sh,v):null,
      evidence(frameCheck,()=>continuityReview(ctx),prepare),
      div("ds-line",h("h3",{},"Opening frame"),btn("",{icon:"pen",quiet:true,title:"Edit shot direction",onclick:()=>editShot(ctx,sh)})),
      h("p",{},sh.opens||cut.action||sh.action||"Set the opening in Edit shot."),
      div("ds-meta",div("ds-info",label("CAMERA"),h("b",{},cut.framing||cut.size||"Free")),div("ds-info",label("LENGTH"),h("b",{},seconds(sh.length_s)))),
      h("div",{cls:"ds-line ds-ref-title"},h("h3",{},"Linked references"),label(pad(choices.size))),
      missing.length?h("small",{cls:"ds-warning"},"Awaiting approval · "+missing.map(r=>r.name).join(", ")):null,
      choices.size?div("ds-grid",[...choices].map(([key,x])=>take(x,key))):null,
      !choices.size?btn("Open Library",{icon:"folder",onclick:()=>ctx.setTab("library")}):null,
      actual?h("details",{},h("summary",{},"How this version was made"),
        h("p",{},actual.revision?"Edited from v"+actual.revision.parent+" · "+actual.revision.change:
          actual.collage?"Blocking collage":actual.details?"Detail references":actual.made_from?.length?"Image references":"No recorded image references"),
        (actual.made_from||[]).map(r=>h("small",{},(p.library[r.item]?.name||r.item)+" · v"+r.n)),
        actual.anchor?h("small",{},"Matched "+actual.anchor.id+" · v"+actual.anchor.n):null,
        (actual.revision?.references||[]).map(r=>h("small",{},(p.library[r.key]?.name||r.key)+" · v"+r.n))):null,
      links.some(r=>r.previous)?div("ds-links",label("EARLIER APPEARANCES"),links.filter(r=>r.previous).map(r=>
        action("Go to "+r.previous+" for "+r.name,()=>choose(ctx,r.previous),"ds-link",r.name,div("ds-grow"),r.previous,icon("right",13)))):null)),
    div("ds-actions",editMode?btn(busy?"Render in progress":"Create edited draft",{main:true,icon:"pen",disabled:busy||d.pending,onclick:submit}):
      [v&&v.n!==sh.still.approved?btn("Approve v"+v.n,{main:true,icon:"check",onclick:approval}):null,
        v&&v.n===sh.still.approved?btn("Make clip",{main:true,icon:"play",onclick:()=>generate(true)}):null,
        btn(v?"New still":"Make still",{main:!v,icon:"image",onclick:()=>generate()})]));
  const jump=dir=>choose(ctx,ids[idx+dir]);
  const toggle=()=>{
    if(d.playing){redraw();return;}
    if(current.start+d.offset>=total) selectShot(d,ids[0]);
    d.playing=true; d.compare=null; d.tab="direction";
    d.origin=performance.now()-((d.id===sid?current.start:0)+d.offset)*1000;
    ctx.renderWork();
  };
  const time=label(clock(current.start+d.offset));
  const progress=h("i");
  const starts=new Set(p.scenes.map(s=>s.shots[0]));
  const reel=div("ds-reel",ids.map((id,i)=>{
    const shot=p.shots[id], chosen=sid===id?v:picture(shot);
    const tile=action(id+" "+shot.title,()=>{
      if(gallery) d.viewer=true;
      choose(ctx,id);
    },"ds-tile"+(starts.has(id)?" start":""),
      image(chosen?.file,"",wall?384:192),h("span",{},id),
      flagged.has(id)?h("i",{cls:"cr-flag",title:"Check references"},icon("alert",13)):
        shot.still.approved?h("i",{title:"Approved"},icon("check",12)):null,
      sid===id?h("div",{cls:"ds-head"},progress):null);
    tile.setAttribute("aria-current",String(sid===id));
    tile.style.setProperty("--i",Math.min(i,10));
    return tile;
  }));
  reel.addEventListener("wheel",e=>{
    if(!e.deltaX && !e.shiftKey && reel.scrollWidth>reel.clientWidth){
      reel.scrollLeft+=e.deltaY; e.preventDefault();
    }
  },{passive:false});
  const strip=h("section",{cls:"ds-strip","aria-label":"Filmstrip"},
    div("ds-transport",
      div("ds-line",h("h3",{},"Sequence"),label(ids.length+" shots")),
      div("ds-controls",
        btn("",{title:"Previous shot",quiet:true,icon:"forward",disabled:!idx,onclick:()=>jump(-1)}),
        action(d.playing?"Pause sequence":"Play sequence",toggle,"ds-play",icon(d.playing?"pause":"play",17)),
        btn("",{title:"Next shot",quiet:true,icon:"forward",disabled:idx===ids.length-1,onclick:()=>jump(1)}),
        div("ds-time",time,label(" / "+clock(total)))),
      div("ds-line",btn("Storyboard",{quiet:true,icon:"grid",onclick:goBoard}),
        btn("Open cut",{quiet:true,icon:"cut",onclick:()=>ctx.setTab("cut")}))),
    reel);
  const root=div("ds-room"+(d.zoom?" ds-focus":"")+(d.playing?" playing":"")+
    (wall?" ds-wall":"")+(showPanel?" ds-panel-open":"")+(castboard?" has-cast":"")+
    (!old?" reveal":d.move?" moving":""),castboard,canvas,inspect,strip);
  root.style.setProperty("--direction",d.move||1);
  d.move=0; d.swap=false;
  function paintTime(t) {
    progress.style.transform="scaleX("+((t-current.start)/(current.end-current.start))+")";
    const txt=clock(t);
    if(time.textContent!==txt) time.textContent=txt;
  }
  function tick(now) {
    if(!root.isConnected || !d.playing) return;
    if(document.hidden || S.menu || S.drawer || S.root.querySelector(".ads-dialog-bg")) {redraw();return;}
    const t=Math.max(current.start,(now-d.origin)/1000);
    if(t>=current.end) {
      const next=cuts.find(c=>t<c.end);
      selectShot(d,next?.id||ids.at(-1));
      d.playing=!!next;
      d.offset=next?t-next.start:total-cuts.at(-1).start;
      ctx.renderWork();return;
    }
    d.offset=t-current.start;
    paintTime(t);
    requestAnimationFrame(tick);
  }
  paintTime(current.start+d.offset);
  requestAnimationFrame(now=>{
    if(!root.isConnected)return;
    const tile=reel.querySelector('[aria-current=true]');
    if(castboard && d.last===editKey+d.tab) castboard.scrollTop=refTop;
    reel.scrollLeft=left;reel.scrollTop=top;
    if(tile.offsetLeft<reel.scrollLeft || tile.offsetLeft+tile.offsetWidth>reel.scrollLeft+reel.clientWidth)
      reel.scrollLeft=tile.offsetLeft-(reel.clientWidth-tile.offsetWidth)/2;
    if(tile.offsetTop<reel.scrollTop || tile.offsetTop+tile.offsetHeight>reel.scrollTop+reel.clientHeight)
      reel.scrollTop=tile.offsetTop-(reel.clientHeight-tile.offsetHeight)/2;
    const sc=root.querySelector(".ds-inspect .ds-scroller");
    if(d.last===editKey+d.tab) sc.scrollTop=d.scroll||0;
    d.last=editKey+d.tab;d.scroll=sc.scrollTop;
    sc.onscroll=()=>{d.scroll=sc.scrollTop;};
    if(d.playing) tick(now);
  });
  return root;
}
