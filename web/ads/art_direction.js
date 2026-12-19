import {h,btn} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const note=t=>h("small",{},t);
const kicker=t=>h("span",{cls:"art-kicker"},t);
const route="/ads/api/director/art";

export function artDirection(ctx,initial="",onSaved=null){
  const {S}=ctx,p=S.data.project;
  const stamp={name:S.name,created:p.created,rev:p.rev};
  const status=h("small",{cls:"grow",role:"status"},"Gathering references…");
  const shell=box("art-board ads-scroll");
  let data,board,previous,idx=0,busy=false,dirty=false;
  const close=btn("Close",{onclick:()=>modal.remove()});
  const draft=btn("Save draft",{disabled:true,onclick:()=>save("draft")});
  const apply=btn("Approve treatment",{main:true,disabled:true,onclick:()=>save("approve")});
  const modal=ctx.dialog("Art direction",shell,[status,close,draft,apply],{stay:true});
  const current=()=>modal.isConnected&&S.name===stamp.name&&S.data.project.created===stamp.created&&S.data.project.rev===stamp.rev;
  const notes=h("textarea",{rows:2,maxlength:600,placeholder:"What should the audience notice or feel?","aria-label":"Art direction brief"});
  notes.value=initial;
  function pending(value){
    busy=value;shell.inert=value;
    draft.disabled=value||!data||(!dirty&&data.status!=="draft");
    apply.disabled=value||!data||!dirty&&data.status==="approved";
  }
  function modified(){
    dirty=true;apply.disabled=false;draft.disabled=false;
    status.textContent="Draft · Approval applies to future built prompts.";
  }
  function field(obj,key,label,lines=2){
    const t=h("textarea",{rows:lines,maxlength:180,"aria-label":label,oninput:e=>{obj[key]=e.target.value;modified();}});
    t.value=obj[key];
    return h("label",{cls:"art-field"},kicker(label),t);
  }
  function palette(){
    return box("art-palette",["shadow","midtone","highlight","accent"].map(k=>{
      const hex=note(board.palette[k]);
      const input=h("input",{type:"color","aria-label":k,value:board.palette[k],oninput:e=>{
        board.palette[k]=e.target.value.toUpperCase();hex.textContent=board.palette[k];modified();
      }});
      return h("label",{},input,kicker(k),hex);
    }));
  }
  function figure(r,role){
    const image=r.file?h("img",{src:ctx.media(r.file,512),alt:r.name||r.title,loading:"lazy"}):
      box("art-blank",kicker(role),note(r.detail||"Awaiting design"));
    return h("figure",{title:r.detail||r.title||r.name},image,h("figcaption",{},
      h("strong",{},r.name||r.title||r.id),note(role+(r.n?" · v"+r.n:" · planned"))));
  }
  function draw(){
    const scene=data.scenes[idx],direction=board.scenes[scene.id];
    const select=h("select",{"aria-label":"Art direction scene",onchange:e=>{idx=Number(e.target.value);draw();}},
      data.scenes.map((s,i)=>h("option",{value:i,selected:i===idx},String(i+1).padStart(2,"0")+" / "+s.title)));
    const ref=scene.references.map(r=>figure(r,({person:"Wardrobe",object:"Prop",place:"Location"})[r.kind]||r.kind));
    const frames=scene.frames.map(r=>figure(r,r.id));
    const review=box("art-section",box("art-row",kicker("Scene direction"),select),
      scene.beat?h("strong",{},scene.beat):null,
      ref.length?box("art-strip",ref):note("Link cast, props or locations to populate the mood board."),
      field(direction,"lighting","Lighting · all shots in this scene"),field(direction,"performance","Playable action"),
      frames.length?kicker("Approved openings"):null,frames.length?box("art-strip art-frames",frames):
        note("Approved openings will appear here alongside the treatment."),
      h("details",{},h("summary",{},"Lighting across "+data.scenes.length+" scenes"),
        data.scenes.map((s,i)=>box("art-line",btn(String(i+1).padStart(2,"0")+" · "+s.title,
          {quiet:true,onclick:()=>{idx=i;draw();shell.scrollTop=0;}}),note(board.scenes[s.id].lighting)))));
    const clear=btn(data.has_draft?"Discard saved draft":"Remove approval",{quiet:true,onclick:()=>save(data.has_draft?"discard":"clear")});
    const left=box("art-section",box("art-row",kicker("Film treatment"),note(data.aspect||"")),
      h("strong",{},data.title),palette(),field(board,"intent","Creative intent"),
      field(board,"motif","Recurring visual motif"),field(board,"texture","Material and texture"),
      field(board,"composition","Composition"),
      data.look?note("Project style · "+data.look):null,
      data.has_draft||data.status==="approved"||data.status==="changed"?clear:null);
    const undo=previous?btn("Undo AI draft",{quiet:true,onclick:()=>{board=previous;previous=null;modified();draw();}}):null;
    shell.replaceChildren(box("art-brief",notes,box("art-row",undo,
      btn("Draft with local AI",{onclick:suggest}))),
      ...(data.status==="changed"?[note("The plan or style changed. Earlier film notes are shown for revision. Scene guidance has reset.")]:[]),
      box("art-columns",left,review),
      note("Approval guides Direct shots, new designs and built still prompts. Existing media and saved wording stay unchanged."));
  }
  async function suggest(){
    if(!current()||busy)return;
    pending(true);status.textContent="Developing all "+data.scenes.length+" scenes locally…";
    try{
      const answer=await ctx.post(route,{...stamp,key:data.key,op:"suggest",notes:notes.value,board});
      if(!current())return;
      previous=board;board=answer.board;modified();draw();
      status.textContent="AI draft · Review each scene before approval.";
    }catch(e){status.textContent=e.message;}
    finally{pending(false);}
  }
  async function save(op){
    if(!current()||busy)return;
    pending(true);close.disabled=true;
    try{
      await ctx.post(route,{...stamp,key:data.key,op,board});
      modal.remove();
      onSaved?.();
      if(S.name===stamp.name&&S.data.project.created===stamp.created){
        await ctx.reload();
        ctx.toast({approve:"Art direction approved.",draft:"Draft saved. Active direction unchanged.",clear:"Approval removed.",discard:"Draft discarded."}[op]);
      }
    }catch(e){status.textContent=e.message;}
    finally{pending(false);close.disabled=false;}
  }
  ctx.get(route+"?"+new URLSearchParams(stamp)).then(d=>{
    if(!current()||d.rev!==stamp.rev||d.created!==stamp.created)throw Error("The film changed. Reopen Art direction.");
    data=d;board=d.board;draw();pending(false);
    status.textContent=d.status==="approved"?"Approved · Applied to new work.":d.status==="saved"?
      "Saved draft · "+(d.active?"Earlier approval still active.":"Pending approval."):"Draft · Edit directly or ask local AI.";
  }).catch(e=>{status.textContent=e.message;});
  return modal;
}
