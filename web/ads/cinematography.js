import {h,btn} from "./ui.js";
import {rehearsal} from "./previz.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const small=text=>h("small",{},text);
const bold=text=>h("strong",{},text);
const quantity=(n,word)=>n+" "+word+(n===1?"":"s");
const options=[["still","Preserve cameras"],["balanced","Balanced"],["fluid","More movement"]];
const cuts=scenes=>scenes.flatMap(sc=>sc.rows);
export function eligible(scenes,previous){
  return new Set(cuts(scenes).filter(r=>!r.protected&&(!previous||previous.has(r.key))).map(r=>r.key));
}
export function summary(scenes,selected){
  const rows=cuts(scenes).filter(r=>!r.protected&&selected.has(r.key));
  return {count:rows.length,moves:rows.filter(r=>r.next_camera!==r.camera).length,
    scenes:scenes.filter(s=>s.rows.some(r=>!r.protected&&selected.has(r.key))).length};
}

export function filmDirection(ctx,shot){
  let p=ctx.S.data.project,plan,scene,row,selected=new Set(),busy=false;
  let mode="balanced";
  const panel=box("dp-panel");
  const status=h("small",{role:"status",cls:"dp-status"});
  const undo=btn("Undo film pass",{onclick:()=>commit(true)});
  const save=btn("Apply selected",{main:true,onclick:()=>commit(false)});
  const close=btn("Close",{onclick:()=>modal.remove()});
  const modal=ctx.dialog("Autonomous cinematography",panel,[status,undo,close,save],{stay:true});
  const here=()=>modal.isConnected&&ctx.S.name===p.name;
  const stamp=()=>({name:p.name,created:p.created,rev:p.rev,mode});
  function sync(message){
    const scenes=plan?.scenes||[];
    const n=summary(scenes,selected);
    undo.hidden=!plan?.undo;
    undo.disabled=busy;
    save.disabled=busy||!n.count;
    status.textContent=message||(n.count?
      quantity(n.count,"cut")+" in "+quantity(n.scenes,"scene")+" · "+quantity(n.moves,"new camera move")+" · Future renders only":
      "No cuts selected. Existing media stays unchanged.");
    panel.inert=busy;
    panel.setAttribute("aria-busy",String(busy));
  }
  async function load({next=mode,ai=false,reset=false,message="",clearAI=false}={}){
    const old=plan;
    busy=true;
    sync(ai?"Planning scene emphasis with "+plan.model+" locally…":"Preparing the film plan…");
    try{
      const data=await ctx.post("/ads/api/cinema/film",{...stamp(),mode:next,ai,model:plan?.model,
        beats:reset||clearAI?{}:plan?.beats||{}});
      if(!here())return;
      plan=data;
      mode=next;
      selected=eligible(data.scenes,old&&!reset?selected:null);
      scene=data.scenes.find(s=>s.id===scene?.id)||
        data.scenes.find(s=>s.rows.some(r=>r.id===shot))||data.scenes[0];
      row=scene?.rows.find(r=>r.key===row?.key)||scene?.rows.find(r=>r.id===shot)||scene?.rows[0];
      busy=false;
      draw(message);
    }catch(e){
      busy=false;
      if(old)draw(e.message);
      else{
        panel.replaceChildren(btn("Retry",{onclick:()=>load()}));
        sync(e.message);
      }
    }
  }
  async function commit(back){
    busy=true;
    close.disabled=true;
    sync(back?"Restoring direction…":"Saving the selected cuts…");
    try{
      const result=await ctx.post("/ads/api/cinema/commit",{...stamp(),undo:back,beats:plan.beats,selected:[...selected]});
      await ctx.reload();
      if(!here())return;
      p=ctx.S.data.project;
      plan=null;
      await load({reset:true,message:(back?"Restored ":"Applied direction to ")+quantity(result.changed,"cut")+"."});
    }catch(e){busy=false;sync(e.message);}
    finally{close.disabled=false;}
  }
  function draw(message){
    const {scenes,beats}=plan;
    const all=eligible(scenes);
    const ai=Object.keys(beats).length>0;
    const profile=h("select",{"aria-label":"Camera profile",onchange:e=>load({next:e.target.value})},
      options.map(([value,name])=>h("option",{value,selected:mode===value},name)));
    const head=box("dp-head",box("",bold(quantity(scenes.length,"scene")+"  /  "+quantity(cuts(scenes).length,"cut")),
      small(ai?"Scene emphasis by "+plan.model:"Automatic plan · Script and timing")),
      profile,btn(ai?"Use automatic plan":"Plan with local AI",{icon:"focus",disabled:!all.size&&!ai,
        title:ai?"Return to the script and timing plan":"Use "+plan.model+" to choose each scene’s key moment",
        onclick:()=>load({clearAI:ai,ai:!ai})}));
    const rail=box("dp-rail"),list=box("dp-list"),detail=box("dp-detail");
    const count=box("dp-count");
    const toolbar=box("dp-bar",count,
      btn("Preview rough cut",{icon:"film",disabled:!cuts(scenes).length,
        onclick:()=>rehearsal(ctx,{mode,beats:plan.beats,selected:[...selected]})}),
      btn("Select all",{quiet:true,onclick:()=>{selected=new Set(all);update();}}),
      btn("Clear",{quiet:true,onclick:()=>{selected.clear();update();}}));
    const checks=[];
    function check(rows,name){
      const ids=rows.filter(r=>!r.protected).map(r=>r.key);
      const input=h("input",{type:"checkbox","aria-label":name,disabled:!ids.length,onchange:()=>{
        for(const id of ids)input.checked?selected.add(id):selected.delete(id);
        update();
      }});
      checks.push({input,ids});
      return input;
    }
    function update(msg){
      for(const {input,ids} of checks){
        const n=ids.filter(k=>selected.has(k)).length;
        input.checked=n>0&&n===ids.length;
        input.indeterminate=n>0&&n<ids.length;
      }
      count.textContent=selected.size+" of "+quantity(all.size,"eligible cut")+" selected";
      sync(msg);
    }
    for(const s of scenes){
      const pick=h("button",{type:"button","aria-pressed":String(s===scene),
        onclick:()=>{scene=s;row=s.rows.find(r=>r.key===s.emphasis)||s.rows[0];draw();}},
        small("SCENE "+s.id+"   /   "+s.seconds+"s"),bold(s.title||s.place||"Untitled"),
        box("dp-beats",s.rows.map(r=>h("i",{cls:r.key===s.emphasis?"is-key":"",style:{flexGrow:r.seconds,height:4+r.depth*2+"px"}}))));
      rail.append(box("dp-option",check(s.rows,"Include scene "+s.id),pick));
    }
    if(scene){
      list.append(box("dp-intro",bold(scene.title||"Scene "+scene.id),scene.intent&&small(scene.intent),
        scene.turn&&box("",scene.turn),scene.skipped.length?small("Direct first · "+scene.skipped.join(", ")):null));
      for(const r of scene.rows){
        const select=h("button",{type:"button","aria-pressed":String(r===row),"aria-label":"Inspect "+r.key,
          onclick:()=>{row=r;draw();}},
          box("dp-line",bold(r.key+"   /   "+r.size),small(r.seconds+"s")),
          box("dp-line",r.title||r.subject||"Untitled"),
          small(r.protected||r.role+(r.next_camera!==r.camera?" · New move":"")));
        list.append(box("dp-option",check([r],"Include "+r.key),select));
      }
    }
    if(row){
      const opening=scene.rows.find(r=>r.id===row.id&&!r.index);
      const file=opening?.file;
      const frame=box("dp-frame",file?h("img",{src:ctx.media(file,800),alt:row.id+" opening still"}):small("No opening still"),
        file&&small(row.id+" · Opening still"));
      const details=box("dp-copy",
        box("dp-line",bold(row.key+"   /   "+row.role),small(row.key===scene.emphasis?scene.source:row.seconds+"s")),
        row.protected&&box("dp-fixed",row.protected+" · Unchanged"),
        bold(row.title||row.subject||row.id),
        box("dp-caption",row.action),
        small("CAMERA"),row.next_camera!==row.camera&&h("del",{},row.camera),box("",row.next_camera),
        !row.protected&&small(row.why),
        small("COMPOSITION & LIGHT"),box("",row.next_look||"No look instructions"),
        row.match&&small("Lighting reference · "+row.match),
        row.notes.map(n=>box("dp-fixed",n)));
      detail.append(frame,details);
    }else detail.append(small("Direct the shots in this scene to generate a camera plan."));
    const note=small("Existing looks, approved openings, kept takes and locked scenes are preserved. Planned moves stay in place.");
    panel.replaceChildren(head,toolbar,box("dp-grid",rail,list,detail),note);
    update(message);
    for(const el of [rail,list]){
      const target=el.querySelector('[aria-pressed="true"]');
      if(target){
        const top=target.getBoundingClientRect().top-el.getBoundingClientRect().top;
        if(top+target.offsetHeight>el.clientHeight)el.scrollTop=top-10;
      }
    }
  }
  load();
}
