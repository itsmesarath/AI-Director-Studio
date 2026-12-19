import {h,btn} from "./ui.js";
import {scriptDraft} from "./story.js";

const path="/ads/api/director/development";
const box=(cls,...kids)=>h("div",{cls},kids);
const note=text=>h("small",{},text);
const label=text=>h("span",{cls:"art-kicker"},text);
const field=(title,value)=>h("label",{cls:"art-field"},label(title),value);

export function visualDevelopment(ctx,idea="",notes="",saved=null){
  const {S}=ctx,p=S.data.project,visit=S.visit;
  const stamp={name:S.name,created:p.created,rev:p.rev};
  const fresh=!Object.keys(p.shots).length;
  const initial=fresh?scriptDraft(S).text:"";
  const shell=box("art-board dev-board ads-scroll");
  const status=h("small",{cls:"grow",role:"status"},"Opening your development workspace…");
  const close=btn("Close",{onclick:()=>modal.remove()});
  const apply=btn("Apply look",{disabled:true,onclick:()=>commit(false)});
  const produce=btn("Review production",{disabled:true,main:true,onclick:review});
  const modal=ctx.dialog("Visual development",shell,[status,close,apply,produce],{stay:true});
  const live=()=>modal.isConnected&&S.name===stamp.name&&S.visit===visit&&S.data?.project?.created===stamp.created;
  const brief=h("textarea",{rows:5,maxlength:18000,placeholder:"A 21-second silent film. At a rainy tram stop, a woman folds a paper crane…"});
  const direction=h("textarea",{rows:2,maxlength:600,placeholder:"Keep the ink line delicate. Explore warm light against cool rain."});
  brief.value=idea||initial;
  direction.value=notes;
  let data={},choice="",pending=false,timer,opened=false;
  function ready(){
    apply.disabled=produce.disabled=pending||!!data.busy||!choice||!data.key;
    shell.inert=pending;
  }
  async function request(text,fn){
    if(pending||!live())return;
    if(S.data.project.rev!==stamp.rev){status.textContent="Film updated. Reopen Visual development.";return;}
    pending=true;status.textContent=text;ready();
    try{await fn();}
    catch(e){status.textContent=e.message;}
    finally{pending=false;close.disabled=false;ready();}
  }
  const post=(op,extra={})=>ctx.post(path,{...stamp,op,key:data.key,choice,...extra});
  function display(d){
    if(!live())return;
    if(d.rev!==stamp.rev||d.created!==stamp.created)throw Error("Film updated. Reopen Visual development.");
    if(data.key!==d.key)choice="";
    data=d;
    if(!opened){
      if(!idea&&(!initial||initial===S.data.script))brief.value=d.idea||brief.value;
      if(!notes)direction.value=d.notes||"";
      opened=true;
    }
    draw();
    status.textContent=d.busy?(d.rendering?d.message||"Rendering sample frames…":"Developing the film…"):
      d.message||(d.key?"Choose a look. Approving it affects future renders.":"Local AI · Review the plan before saving changes.");
    clearTimeout(timer);
    if(d.busy)timer=setTimeout(()=>{if(live())load();},3000);
  }
  function load(){
    return request("Checking your draft…",async()=>display(await ctx.get(path+"?"+new URLSearchParams(stamp))));
  }
  function commit(start,filmKey){
    return request(start?"Starting production…":"Saving the selected look…",async()=>{
      close.disabled=true;
      const r=await post(start?"produce":"apply",{confirm:start?"APPLY_AND_PRODUCE":"APPLY_LOOK",film_key:filmKey});
      if(!r.applied)throw Error("Reopen development to verify the plan.");
      modal.remove();saved?.();
      if(S.name!==stamp.name||S.visit!==visit||S.data.project.created!==stamp.created)return;
      if(fresh&&scriptDraft(S).text===brief.value)scriptDraft(S,S.data.script||"");
      await ctx.reload();
      if(r.job){S.data.production=r.job;ctx.watchRuns?.();}
      ctx.toast(r.blocked?"Look saved. Production paused. "+r.blocked:start?"Production started. Ask the Director for status.":"Look approved. Refine it in Art direction.",r.blocked?"bad":undefined);
    });
  }
  function review(){
    return request("Checking production requirements…",async()=>{
      const plan=await post("review");
      if(!live())return;
      if(plan.blocked)throw Error(plan.blocked);
      const look=data.options.find(o=>o.id===choice);
      const pane=box("art-board",box("art-section",label("Autonomous production · "+look.name),
        h("strong",{},data.title),note(plan.steps),note("Local reviewer · "+plan.model),
        note((data.new_plan?"Save this script and shot plan. ":"Keep approved media. ")+
          "Check the opening action, composition, lighting, palette and texture against this look before animation. Approve passing work, allow one retry per new opening or clip, assemble the cut, export and scan it."),
        note("Rendering can take hours. The Director pauses on unresolved issues. Ask for production status or pause production in chat.")));
      const popup=ctx.dialog("Produce film",pane,[btn("Back",{onclick:()=>popup.remove()}),
        btn("Apply & produce film",{main:true,onclick:()=>{popup.remove();commit(true,plan.key);}})],{stay:true});
      status.textContent="Production plan ready.";
    });
  }
  function card(o){
    const board=o.board;
    const swatches=box("dev-palette",["shadow","midtone","highlight","accent"].map(k=>
      h("span",{style:{backgroundColor:board.palette[k]},title:k+" · "+board.palette[k]})));
    const choose=btn(choice===o.id?"Selected · "+o.id:"Choose "+o.id,{main:choice===o.id,disabled:data.busy,onclick:()=>{
      choice=o.id;draw();ready();status.textContent=o.name+" selected. Existing media stays in place.";
      shell.querySelector('[data-look="'+choice+'"] button')?.focus({preventScroll:true});
    }});
    choose.setAttribute("aria-pressed",String(choice===o.id));
    return h("article",{cls:"art-section dev-card"+(choice===o.id?" chosen":""),"data-look":o.id},
      box("art-row",label("Look "+o.id),choose),h("strong",{},o.name),
      o.sample?h("img",{src:o.sample,alt:o.name+" · "+data.hero.title}):null,swatches,
      o.portrait?box("dev-item dev-crop "+o.portrait.state,label("Framing"),note(o.portrait.label)):null,
      ...[["Light",board.scenes[data.scene].lighting],["Composition",board.composition],
          ["Texture",board.texture],["Wardrobe",o.wardrobe],["Environment",o.set]].map(([k,v])=>box("dev-item",label(k),note(v))));
  }
  function draw(){
    const d=data,shots=d.shots||p.scenes.flatMap(sc=>sc.shots.map(id=>({...p.shots[id],id})));
    const shot=h("select",{"aria-label":"Sample shot"},shots.map(s=>h("option",{value:s.id},s.id+" · "+s.title)));
    if(d.hero)shot.value=d.hero.id;
    const make=btn(d.key?"Redraft three looks":"Develop three looks",{disabled:d.busy,main:true,onclick:()=>
      request(fresh?"Writing the screenplay and designing three looks…":"Developing treatments for this frame…",async()=>{
        const same=!fresh||d.idea===brief.value;
        display(await post("draft",{idea:fresh?brief.value:"",notes:direction.value,shot:same?shot.value:""}));
      })});
    const changed=d.key&&((fresh&&brief.value!==d.idea)||direction.value!==d.notes);
    const editor=box("art-section",fresh?field("Film idea or screenplay",brief):null,
      field("Visual direction · optional",direction),box("art-row",
      shots.length?field("Compare the same moment",shot):note("Local writer · "+p.aspect+" · "+p.fps+" fps"),make),
      d.key?note("Redrafting replaces these choices. Keep the same brief to preserve the shot plan."):null);
    if(!d.key||changed){
      shell.replaceChildren(box("dev-intro",label("01   /   Screenplay      ·      02   /   Look      ·      03   /   Production"),
        h("strong",{},fresh?"From an idea to a film":"One scene, three interpretations"),
        note(changed?"Your brief differs from the saved draft. Redraft the looks to use these changes.":"Compare palettes, lighting, costumes and sets. Render matching concept frames with Ideogram before committing.")),editor);
      if(changed)shell.append(btn("Return to saved draft",{onclick:()=>{brief.value=d.idea;direction.value=d.notes;draw();}}));
      return;
    }
    const seconds=shots.reduce((t,x)=>t+Number(x.seconds),0);
    const missing=d.options.filter(o=>!o.sample).length;
    const render=btn(missing===3?"Render 3 samples":"Render missing samples",{disabled:!d.available||d.busy,onclick:()=>
      request("Starting local samples…",async()=>{
        await post("samples",{confirm:"RENDER_LOOKS"});
        display({...d,busy:true,rendering:true,message:"Rendering with Ideogram…"});
      })});
    const pause=btn("Pause after frame",{onclick:()=>request("Pausing…",async()=>{
      await post("pause");status.textContent="Finishing this frame before pausing.";clearTimeout(timer);timer=setTimeout(load,3000);
    })});
    shell.replaceChildren(box("art-row",box("dev-intro",label(shots.length+" shots · "+Number(seconds.toFixed(2))+" s · "+d.aspect),
      h("strong",{},d.title)),d.rendering?pause:missing?render:note("Three samples · Ideogram 4.6")),
      box("dev-item",label(d.hero.id+" · "+d.hero.title+(d.hero.version?" · Approved still v"+d.hero.version:" · From text")),note(d.hero.instant),
        !d.available&&missing?note("Enable Ideogram 4.6 to render sample artwork."):null),
      h("details",{},h("summary",{},"Review screenplay & Library"),
        box("art-section",note(d.cast.map(i=>i.name).join(" · ")),...(d.notes_from_plan||[]).map(x=>note(String(x))),
          shots.map(s=>box("dev-item",label(s.id+" · "+s.title+" · "+s.seconds+" s"),note(s.action))))),
      box("dev-options",d.options.map(card)),
      h("details",{open:!!((idea&&idea!==d.idea)||(notes&&notes!==d.notes))},h("summary",{},"Refine the brief or change the sample shot"),editor));
  }
  load();
  return modal;
}
