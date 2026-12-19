import {h,btn} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const small=text=>h("small",{},text);
const strong=text=>h("strong",{},text);
const key=r=>r.id+"."+r.index;
const label=r=>r.id+" / "+(r.index+1);
const time=n=>Number(n.toFixed(2))+"s";

export function edits(rows,drafts){
  return rows.flatMap(r=>{
    const d=drafts.get(key(r));
    if(!d)return [];
    const camera=d.camera.trim(),look=d.look.trim();
    return camera===r.camera&&look===r.look?[]:[{id:r.id,index:r.index,camera,look}];
  });
}
export function shotFrame(rows,row){
  return rows.find(r=>r.id===row.id&&!r.index)?.frame;
}

export function cinema(ctx,sh,open){
  let p=ctx.S.data.project;
  let scene=p.scenes.find(s=>s.shots.includes(sh.id))?.id||p.scenes[0]?.id;
  let data,active,busy=false,saving=false;
  const drafts=new Map(),ideas=new Map();
  const panel=box("ci-panel"),status=h("small",{role:"status",cls:"ci-status"});
  const choose=h("select",{"aria-label":"Scene direction",onchange:()=>load(choose.value)},
    p.scenes.map(s=>h("option",{value:s.id},"Scene "+s.id+(s.title?"  ·  "+s.title:""))));
  const undo=btn("Undo last save",{onclick:()=>save(true)});
  const apply=btn("Save direction",{main:true,onclick:()=>save(false)});
  const close=btn("Close",{onclick:()=>modal.remove()});
  const modal=ctx.dialog("Cinematic intelligence",panel,[status,undo,close,apply],{stay:true});
  const here=()=>modal.isConnected&&ctx.S.name===p.name;
  const stamp=()=>({name:p.name,created:p.created,rev:p.rev,scene});
  const sequence=box("ci-list"),strip=box("ci-strip"),preview=box("ci-preview"),editor=box("ci-edit");
  function sync(message){
    const changes=edits(data?.rows||[],drafts);
    const invalid=changes.some(c=>!c.camera);
    const dirty=new Set(changes.map(key));
    choose.disabled=busy||!!changes.length;
    undo.hidden=!data?.undo;
    undo.disabled=busy||!!changes.length||data?.locked;
    apply.disabled=busy||!changes.length||invalid||data?.locked;
    close.disabled=saving;
    close.querySelector("span").textContent=changes.length?"Discard & close":"Close";
    status.textContent=message||(data?.locked?"Scene locked":invalid?"Enter a camera move or static.":changes.length?
      changes.length+" unsaved · Save or discard before changing scenes.":"Edits affect future renders only.");
    for(const node of panel.querySelectorAll("[data-cut]")){
      node.classList.toggle("changed",dirty.has(node.dataset.cut));
      node.setAttribute("aria-pressed",String(node.dataset.cut===key(active)));
    }
    for(const el of editor.querySelectorAll("input,textarea,button"))el.disabled=busy||!!data?.locked;
    const jump=preview.querySelector("button");
    if(jump)jump.disabled=busy||!!changes.length;
  }
  async function load(id,preferred,message){
    scene=id;
    choose.value=id;
    data=null;
    busy=true;
    drafts.clear();
    ideas.clear();
    panel.replaceChildren(choose);
    sync("Reading scene and opening stills…");
    try{
      data=await ctx.post("/ads/api/cinema/scene",stamp());
      if(!here())return;
      busy=false;
      const rows=data.rows;
      panel.replaceChildren(box("ci-head",choose,strong(rows.length+" cuts  /  "+time(data.seconds)),
        small(data.light||"No lighting note")));
      if(data.skipped.length)panel.append(small("Direct shots first for "+data.skipped.join(", ")));
      if(!rows.length){sync("No directed cuts in this scene.");return;}
      if(data.intent||data.turn)panel.append(box("ci-story",data.intent&&box("",strong("Intent  "),data.intent),
        data.turn&&box("",strong("Turn  "),data.turn)));
      panel.append(box("ci-rhythm",small("Framing  /  taller is closer · width follows duration"),strip),
        box("ci-body",sequence,preview,editor));
      sequence.replaceChildren();
      strip.replaceChildren();
      for(const r of rows){
        const props={"data-cut":key(r),type:"button",title:label(r)+" · "+r.title+" · "+time(r.seconds),
          onclick:()=>{if(!busy)select(r);}};
        strip.append(h("button",{...props,"aria-label":"Go to "+label(r),style:{flexGrow:r.seconds}},
          h("i",{style:{height:(20+12*r.depth)+"%"}}),h("span",{},r.size||"—")));
        sequence.append(h("button",props,
          box("ci-number",small(label(r)),strong(r.size||"—")),
          box("ci-name",strong(r.title||r.subject||r.id),small(r.phase+" · "+time(r.seconds)+(r.notes.length?" · Check":"")))));
      }
      select(rows.find(r=>key(r)===preferred)||rows[0],message);
    }catch(e){busy=false;sync(e.message);}
  }
  function select(r,message){
    active=r;
    const frame=shotFrame(data.rows,r),d=drafts.get(key(r))||r;
    const idea=ideas.get(key(r))||r.proposal;
    const img=frame?.file;
    preview.replaceChildren(box("ci-picture",img?h("img",{src:ctx.media(img,800),alt:r.id+" opening still"}):
      small(frame?.missing?"Still unavailable":"No opening still")),
      box("ci-meta",small(r.id+" · Opening still"+(img?" · "+(frame.approved?"Approved":"Draft")+" v"+frame.n:"")),
        img&&box("ci-colors",frame.colors.map(background=>h("i",{style:{background},title:background})),small(frame.luma+"% luma")),
        r.index?small("This cut starts later in the shot."):null,
        btn("Open shot",{quiet:true,onclick:()=>{modal.remove();open(r.id);}})));
    const camera=h("input",{type:"text","aria-label":"Camera",maxlength:200,oninput:stage});
    const look=h("textarea",{"aria-label":"How it looks",maxlength:400,rows:4,oninput:stage});
    camera.value=d.camera;
    look.value=d.look;
    function stage(){
      if(camera.value.trim()===r.camera&&look.value.trim()===r.look)drafts.delete(key(r));
      else drafts.set(key(r),{camera:camera.value,look:look.value});
      sync();
    }
    async function suggest(){
      busy=true;
      sync("Directing this cut locally with "+data.model+"…");
      try{
        const answer=await ctx.post("/ads/api/cinema/suggest",{...stamp(),model:data.model,id:r.id,index:r.index,
          draft:{camera:camera.value,look:look.value}});
        if(!here())return;
        ideas.set(key(r),answer);
        busy=false;
        select(r,answer.with_image?"Reviewed the opening still and cut plan locally.":"Reviewed the cut plan locally.");
        editor.querySelector(".ci-idea").scrollIntoView({block:"nearest"});
      }catch(e){busy=false;sync(e.message);}
    }
    editor.replaceChildren(box("ci-line",strong(label(r)+"  ·  "+r.phase),small(time(r.start)+"  ·  "+[r.size,r.angle||"Eye level"].filter(Boolean).join(" / "))),
      r.purpose&&strong(r.purpose),h("details",{cls:"ci-action"},h("summary",{},r.subject?"Action · "+r.subject:"Action"),r.action),
      r.notes.map(n=>box("ci-note",n)),
      h("label",{},"Camera",camera),h("label",{},"How it looks",look),
      box("ci-idea",box("ci-line",strong(ideas.has(key(r))?data.model:"Direction idea"),btn("Ask local AI",{quiet:true,onclick:suggest})),
        ideas.has(key(r))&&small(idea.reason),box("",idea.camera+" · "+idea.look),
        box("ci-line",btn("Use idea",{onclick:()=>{camera.value=idea.camera;look.value=idea.look;stage();}}),
          btn("Reset cut",{quiet:true,onclick:()=>{drafts.delete(key(r));select(r);}}))));
    sync(message);
    editor.scrollTop=0;
    sequence.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:"nearest"});
  }
  async function save(back){
    saving=true;
    busy=true;
    sync("Saving direction…");
    try{
      await ctx.post("/ads/api/cinema/apply",{...stamp(),undo:back,changes:edits(data.rows,drafts)});
      await ctx.reload();
      if(!here())return;
      saving=false;
      p=ctx.S.data.project;
      await load(scene,key(active),back?"Direction restored.":"Direction saved.");
    }catch(e){saving=false;busy=false;sync(e.message);}
  }
  load(scene,sh.id+".0");
}
