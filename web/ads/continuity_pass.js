import {h,btn,icon} from "./ui.js";
import {sceneReview} from "./scene_review.js";

const approved=record=>record?.versions?.find(v=>v.n===record.approved);
const visible=record=>approved(record)||record?.versions?.at(-1);
const compact=text=>String(text||"").replace(/\s+/g," ").trim();

// A link is a candidate. Only the version's input hashes document what reached the render.
export function checkFrame(data,id,v=visible(data.project.shots[id]?.still)) {
  const shot=data.project.shots[id],state=data.states?.stills?.[id],links=data.connections?.[id]||[];
  const items=v?.source==="upload"||v?.provenance?.filename?null:v?.inputs?.items;
  const rows=links.map(r=>{
    const current=approved(data.project.library[r.id]),used=items?.[r.id];
    const status=!current?.sha256?"unapproved":!v?"planned":used===current.sha256?"used":
      used?"changed":r.kind==="place"?"context":items?"missing":"unknown";
    return {...r,status,sha:current?.sha256};
  });
  const skip=!!state?.not_needed;
  const needs=skip?[]:rows.filter(r=>["missing","unknown","changed","unapproved"].includes(r.status));
  const warnings=[];
  const names=status=>needs.filter(r=>r.status===status).map(r=>r.name).join(", ");
  for(const [status,label] of [["unapproved","Awaiting Library approval"],["changed","Reference changed"],["missing","No image input recorded"],["unknown","No input history"]]) {
    const list=names(status);
    if(list) warnings.push(label+" · "+list);
  }
  const sources={...v?.inputs?.matches};
  const anchor=v?.inputs?.anchor;
  if(anchor) sources[anchor.id]=anchor.sha256;
  if(!skip) for(const [source,hash] of Object.entries(sources)){
    if(approved(data.project.shots[source]?.still)?.sha256!==hash || data.states?.stills?.[source]?.state==="needs_redoing")
      warnings.push("Review changed source · "+source);
  }
  if(!skip && v && v.n===shot.still.approved && !warnings.length && state?.state==="needs_redoing")
    warnings.push(...(state.reasons?.length?state.reasons:["The approved still needs review."]));
  const subjects=rows.filter(r=>r.kind!=="place");
  const count=subjects.filter(r=>r.status==="used").length;
  return {id,shot,v,rows,needs,warnings,skip,count,total:subjects.length};
}

export function checkFilm(data) {
  return data.project.scenes.flatMap(sc=>sc.shots).filter(id=>data.project.shots[id])
    .map(id=>checkFrame(data,id)).filter(r=>!r.skip);
}

// Keep age variants and alternate costumes separate, even when they share a display name.
export function track(frames,id) {
  return frames.flatMap(frame=>{
    const ref=frame.rows.find(r=>r.id===id);
    if(!ref) return [];
    const state=compact(ref.state || frame.shot.uses?.find(u=>u.item===id)?.job);
    return [{frame,ref,state}];
  });
}

const detailLabels={hands_left:"left hand",hands_right:"right hand",shoulder_left:"left shoulder",
  shoulder_right:"right shoulder",footwear:"footwear",canopy:"canopy"};
export function repairDraft(frame) {
  if(!frame.v) return null;
  const seen=new Set(),refs=[],notes=[];
  const candidates=frame.needs.length?frame.needs:frame.rows.filter(r=>r.kind!=="place");
  for(const r of candidates) {
    if(!r.sha || !r.file || r.status==="unapproved" || seen.has(r.sha) || refs.length===3) continue;
    const job=r.state || frame.shot.uses?.find(u=>u.item===r.id)?.job;
    const scope=detailLabels[r.crop]||({person:"age, proportions and clothing",object:"shape, material and colour",place:"architecture and surfaces"}[r.kind]);
    const note="Restore "+r.name+"'s "+scope+" from the corresponding reference.";
    refs.push(r.id);seen.add(r.sha);
    notes.push([note,compact(job||r.cues).slice(0,200)].filter(Boolean).join(" "));
  }
  if(!refs.length) return null;
  const opening=compact(frame.shot.opens||frame.shot.cuts?.[0]?.action).slice(0,410);
  return {refs,detail:frame.rows.some(r=>refs.includes(r.id)&&r.crop),
    text:[...notes,opening?"Keep this staging. "+opening:"","Keep the original crop, scale relationships and lighting."].filter(Boolean).join(" ").slice(0,1600)};
}

export function reviewFilm(ctx,go) {
  const {S,media}=ctx;
  if(S.root.querySelector(".ads-dialog-bg")) return;
  if(S.desk?.playing || S.menu || S.drawer || S.root.querySelector(".ds-menu")){
    S.desk.playing=false;S.menu=false;S.drawer=false;ctx.render();
  }
  const frames=checkFilm(S.data);
  const attention=frames.filter(f=>f.warnings.length);
  const list=h("div",{cls:"cr-list"});
  const filters=h("div",{cls:"cr-filters"});
  const subjects=new Map();
  for(const frame of frames) for(const r of frame.rows) subjects.set(r.id,r);
  const select=h("select",{"aria-label":"Track a subject",onchange:()=>select.value?showTrack(select.value):show(1)},
    h("option",{value:""},"Track a subject…"),
    [...subjects.values()].sort((a,b)=>a.kind.localeCompare(b.kind)||a.name.localeCompare(b.name)).map(r=>
      h("option",{value:r.id},S.data.names?.[r.id]||r.name)));
  const body=h("div",{cls:"cr-review"},
    h("p",{}, "Checks the saved references for each approved still or latest draft. Compare the pictures to verify appearance, scale and prop placement."),
    filters,list);
  const modal=ctx.dialog("Continuity review",body,[btn("Review scene",{main:true,onclick:()=>{modal.remove();sceneReview(ctx,go);}}),btn("Close",{onclick:()=>modal.remove()})]);
  const groups=[["Needs attention",attention],["All shots",frames]];
  const open=id=>{modal.remove();go(id);};
  function showTrack(id) {
    const subject=subjects.get(id);
    if(!subject) return;
    filters.querySelectorAll("button").forEach(el=>el.setAttribute("aria-pressed","false"));
    list.classList.add("cr-track");
    const appearances=track(frames,id);
    const base=subject.file?h("div",{cls:"cr-base"},
      h("img",{src:media(subject.file,240),alt:subject.name}),
      h("b",{},subject.name),h("small",{},"Library · v"+subject.n)):null;
    const tiles=appearances.map(({frame:f,ref,state})=>{
      const why=f.v?.provenance;
      const message={used:why?.made_from?.some(r=>r.item===id)?"Direct input":why?.revision?"Inherited input":"Reference used",changed:"Reference changed",missing:"Not recorded",context:"Context only",
        planned:"Planned",unapproved:"Awaiting approval",unknown:"Unverified"}[ref.status];
      return h("button",{type:"button",cls:"cr-appearance","data-shot":f.id,"data-status":ref.status,onclick:()=>open(f.id),
        title:[f.shot.title,state||f.shot.opens].filter(Boolean).join(" · ")},
        f.v?.file?h("img",{src:media(f.v.file,384),alt:f.shot.title||f.id,loading:"lazy"}):h("span",{},icon("image")),
        h("b",{},f.id+" · "+(f.shot.title||"Untitled")),h("small",{},message),
        state?h("small",{cls:"cr-state"},state):null);
    });
    list.replaceChildren(...(base?[base]:[]),...tiles);
    list.scrollTop=0;
  }
  function show(group){
    list.classList.remove("cr-track");
    select.value="";
    filters.replaceChildren(...groups.map(([name,entries],i)=>h("button",{type:"button",cls:"ads-chip",
      "aria-pressed":String(group===i),onclick:()=>show(i)},name+" · "+entries.length)),select);
    const rows=groups[group][1];
    list.replaceChildren(...rows.map(f=>{
      const summary=f.warnings.join("  ·  ")||(!f.v?"Still not made":f.total?f.count+" of "+f.total+" cast and prop inputs recorded":"No cast or props planned");
      return h("button",{type:"button",cls:"cr-row","data-shot":f.id,"data-risk":String(!!f.warnings.length),
        onclick:()=>open(f.id)},
        f.v?.file?h("img",{src:media(f.v.file,120),alt:"",loading:"lazy"}):icon("image",22),
        h("span",{cls:"ds-info"},h("b",{},f.id+"   "+(f.shot.title||"Untitled shot")),h("small",{},summary)),
        h("span",{cls:"cr-minis"},f.needs.filter(r=>r.file).slice(0,3).map(r=>h("img",{src:media(r.file,96),alt:r.name,loading:"lazy"}))),
        icon("chev"));
    }));
    if(!rows.length) list.append(h("p",{},"No stills to review here."));
    list.scrollTop=0;
  }
  show(attention.length?0:1);
  filters.querySelector("[aria-pressed=true]")?.focus();
}

export function evidence(frame,openReview,prepare) {
  if(frame.skip || !frame.v || (!frame.total && !frame.warnings.length)) return null;
  const risk=!!frame.warnings.length;
  const repair=repairDraft(frame);
  return h("div",{cls:"cr-evidence","data-risk":String(risk)},
    h("button",{type:"button",cls:"cr-summary",title:"Review continuity across the film",onclick:openReview},
      icon(risk?"alert":"layers",15),risk?"Check references":"Cast and prop inputs",
      h("span",{cls:"ds-grow"}),frame.count+" / "+frame.total,icon("chev",14)),
    risk?h("small",{},frame.warnings.join(" · ")):null,
    risk && repair?btn("Prepare edit",{icon:"pen",onclick:()=>prepare(repair)}):null);
}
