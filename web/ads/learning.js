import {h,btn} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const small=text=>h("small",{},text);
const bold=text=>h("strong",{},text);
const field=(label,control)=>h("label",{},small(label),control);
const option=(value,title)=>h("option",{value},title);

export function origin(row){
  return row.id+(row.takes?" · Take "+row.takes.join(", "):" · v"+row.n);
}
export function summary(row){
  if(row.takes)return "Rejected · "+row.reason;
  const title=row.action==="avoid"?"Excluded":row.action==="prefer"?"Preferred":row.action==="teach"?"Guidance saved":row.correction?"Approved edit":"Approved";
  return title+(row.active===false?" · Outdated":"");
}
export function visualLearning(ctx,sid,version,open){
  const p=ctx.S.data.project,sh=p.shots[sid];
  const stamp={name:p.name,created:p.created,rev:p.rev,id:sid,n:version?.n,sha256:version?.sha256};
  const status=h("small",{role:"status"},"Reading this film’s decisions…");
  const shell=box("vl-panel");
  const pause=btn("Pause learning",{disabled:true});
  const modal=ctx.dialog("Visual continuity learning",shell,[status,pause,btn("Close",{onclick:()=>modal.remove()})]);
  let pending=false;
  async function save(change){
    if(pending)return;
    pending=true;
    status.textContent="Saving…";
    try{
      await ctx.post("/ads/api/continuity/feedback",{...stamp,...change});
      if(ctx.S.name!==p.name)return;
      const here=modal.isConnected;
      modal.remove();
      await ctx.reload();
      if(ctx.S.name!==p.name||!here)return;
      visualLearning(ctx,sid,ctx.S.data.project.shots[sid]?.still.versions.find(v=>v.n===version?.n),open);
    }catch(e){status.textContent=e.message;}
    finally{pending=false;}
  }
  function editor(data){
    const select=h("select",{"aria-label":"Still version",onchange:e=>{
      const v=sh.still.versions.find(x=>x.n===Number(e.target.value));
      modal.remove();visualLearning(ctx,sid,v,open);
    }},sh.still.versions.map(v=>option(v.n,"Version "+v.n+(v.n===sh.still.approved?" · Approved":" · Draft"))));
    if(!version)return box("vl-entry",bold(sh.title||sid),small("Choose an existing frame from this film or make a still to record feedback."));
    select.value=String(version.n);
    const mark=data.feedback;
    const target=h("select",{"aria-label":"Linked design"},option("","Frame only"),data.items.map(it=>option(it.id,it.name)));
    const category=h("select",{"aria-label":"Visual trait"});
    const note=h("textarea",{"aria-label":"Visual instruction",maxlength:180,rows:3,
      placeholder:"Optional. Describe what should stay consistent in similar shots."});
    const record=action=>save({action,item:target.value,category:target.value?category.value:"",note:target.value?note.value:""});
    const teach=btn("Save guidance",{main:true,onclick:()=>record("teach")});
    const details=box("vl-fields",field("Visual trait",category),field("Instruction for future shots",note),
      small("Applies to matching designs and states in this scene, starting with this shot."));
    const pick=()=>{
      const item=data.items.find(i=>i.id===target.value);
      details.hidden=!item;
      teach.hidden=!item;
      teach.style.display=item?"":"none";
      category.replaceChildren(...(item?.categories||[]).map(k=>option(k,data.labels[k])));
      if(item?.id===mark.item&&mark.category)category.value=mark.category;
      note.value=item?.id===mark.item?mark.note||"":"";
    };
    target.onchange=pick;
    target.value=data.items.some(i=>i.id===mark.item)?mark.item:"";pick();
    const controls=box("vl-buttons",teach,
      btn("Prefer frame",{disabled:!data.prefer,onclick:()=>record("prefer")}),
      btn("Exclude frame",{disabled:sh.scene_master===version.sha256,onclick:()=>record("avoid")}),
      mark.action?btn("Forget",{quiet:true,onclick:()=>save({action:"forget"})}):null);
    return box("vl-entry",
      box("vl-head",bold(sid+"  /  "+(sh.title||"Untitled shot")),select),
      box("vl-edit",box("vl-image",h("img",{src:ctx.media(version.file,800),alt:sh.title||sid})),
        box("vl-form",bold(mark.action?summary(mark):"Teach the director"),
          small("Choose a design to save guidance, or rate this frame for future matching. Your approvals stay intact."),
          field("Linked design",target),details,controls,
          sh.scene_master===version.sha256?small("Remove the scene master designation before excluding this frame."):null)));
  }
  function paint(data){
    status.textContent=data.paused?"Paused · Explicit exclusions still apply":"Active · Stored in this project";
    pause.disabled=false;pause.querySelector("span").textContent=data.paused?"Resume learning":"Pause learning";
    pause.onclick=()=>save({action:data.paused?"resume":"pause"});
    const rows=data.history;
    const list=box("vl-list",...rows.map(r=>{
      const key=r.item&&p.library[r.item]?.name;
      const info=[key,data.labels[r.category],r.note].filter(Boolean).join(" · ");
      return box("vl-row",r.file?h("img",{src:ctx.media(r.file,140),loading:"lazy",alt:""}):null,
        box("vl-meta",bold(origin(r)),small(summary(r)),info?small(info):null),
        btn("View",{quiet:true,label:"View "+origin(r),onclick:()=>{modal.remove();open(r.id,r.n);}}));
    }));
    const history=box("vl-history",box("vl-head",bold("Film history"),small(rows.length+(rows.length===1?" record":" records"))),
      small("Approvals and edits guide reference selection. Visual rejections guide clip retries with the same opening."),
      rows.length?list:small("No approvals or feedback yet."));
    shell.replaceChildren(editor(data),history);
  }
  async function load(){
    try{
      const data=await ctx.post("/ads/api/continuity/learning",stamp);
      if(modal.isConnected)paint(data);
    }catch(e){status.textContent=e.message;shell.replaceChildren(btn("Retry",{onclick:load}));}
  }
  load();
}
