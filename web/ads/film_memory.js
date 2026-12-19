import {h,btn} from "./ui.js";

const row=(cls,...nodes)=>h("div",{cls},nodes);
const small=text=>h("small",{},text);
const title=text=>h("strong",{},text);
const group=(label,...nodes)=>row("fm-group",title(label),...nodes);
const together=items=>items.filter(Boolean).join(" · ");

function visualState(ctx,m,x,jump,drafts,save){
  const v=m.visual_states?.[x.id];
  if(!v)return null;
  const summary=values=>Object.values(values).map(a=>a.value+" ("+a.shot+" "+a.phase+" · "+a.source+")");
  const changed=Object.entries(v.exit).filter(([k,a])=>a.value!==v.entry[k]?.value);
  const transfer=v.end_owner&&v.owner!==v.end_owner;
  const frame=(pic,label)=>pic?.file&&ctx.media?h("figure",{},
    h("img",{loading:"lazy",src:ctx.media(pic.file,384),alt:x.name+" · "+label}),
    h("figcaption",{},label+" · v"+pic.n)):null;
  const phase=h("select",{"aria-label":"When to apply the change"},
    v.opening?h("option",{value:"opening"},"At opening"):null,h("option",{value:"exit"},"At exit"));
  const options={...m.visual_options};
  for(const kind of v.wear||[])options[kind]=["worn","removed"];
  const fields=Object.entries(options).map(([key,states])=>[key,h("select",{"aria-label":key},
    h("option",{value:""},key[0].toUpperCase()+key.slice(1)),
    states.map(s=>h("option",{value:s},s[0].toUpperCase()+s.slice(1))))]);
  const detail=h("textarea",{rows:2,maxlength:160,"aria-label":"Visual detail",placeholder:"Costume or accessory detail, e.g. left cuff rolled twice"});
  const reset=h("input",{type:"checkbox"});
  const status=h("small",{role:"status"});
  const key=()=>JSON.stringify([m.id,x.id,phase.value]);
  const values=()=>{
    const data={};
    for(const [k,el] of fields)if(el.value)data[k]=el.value;
    if(detail.value.trim())data.detail=detail.value.trim();
    if(reset.checked)data.reset=true;
    return data;
  };
  const submit=data=>save({op:"visual_state",id:m.id,item:x.id,phase:phase.value,values:data},status);
  const clear=btn("Clear saved",{quiet:true,onclick:()=>submit({})});
  const show=()=>{
    const record=v.saved[phase.value];
    const data=drafts.get(key())||record||{};
    for(const [k,el] of fields)el.value=data[k]||"";
    detail.value=data.detail||"";
    reset.checked=!!data.reset;
    clear.hidden=!record;
    status.textContent=phase.value==="exit"?"Applies after the opening, including later shots.":"Applies from this opening until the next change or break in continuity.";
  };
  for(const el of [reset,detail,...fields.map(f=>f[1])])el.addEventListener("input",()=>drafts.set(key(),{...values(),detail:detail.value}));
  phase.addEventListener("change",show);
  show();
  return row("fm-state",
    v.owner?small("Holder · "+v.owner+(transfer?" → "+v.end_owner+" at exit":"")):null,
    v.prop_entry?small("Prop · "+v.prop_entry+(v.prop_exit!==v.prop_entry?" → "+v.prop_exit:"")):null,
    v.accessories?.length?small("Design · "+v.accessories.join(", ")):null,
    summary(v.entry).map(s=>small("Opening · "+s)),
    summary(Object.fromEntries(changed)).map(s=>small("Exit · "+s)),
    Object.entries(v.saved).filter(([,a])=>a.reset).map(([at])=>small("Earlier visual state cleared at "+at)),
    h("details",{},h("summary",{},"Visual memory"+(v.reference?" · "+v.reference.shot:"")),
      row("fm-editor",
        row("fm-pair",frame(v.design,"Library"),frame(v.reference,v.reference?.shot)),
        v.reference?row("fm-neighbor",jump(v.reference.shot),small("Approved opening with this design. Check details by eye.")):null,
        phase,row("fm-pair",fields.slice(0,2).map(f=>f[1])),
        fields.slice(2).map(([kind,el])=>h("label",{cls:"fm-pair"},small(kind),el)),detail,
        h("label",{cls:"ads-tick"},reset,"Start fresh at this point"),
        status,row("dc-row",btn("Save state",{main:true,onclick:()=>submit(values())}),clear))));
}

export function filmMemory(ctx,stamp,turn,go,active,saved){
  const shell=row("dc-work fm-card",small("Reading the film plan…"));
  const drafts=new Map();
  let page=turn.draft?"Decisions":"Story",request=0,writing=false;
  const tabs=["Story","Continuity","Decisions"];
  async function saveState(body,status){
    if(writing||!active())return;
    writing=true;shell.inert=true;
    try{
      await ctx.post("/ads/api/director/film_memory",{...stamp,...body});
      await saved(Object.keys(body.values).length?"Visual state saved.":"Visual state cleared.");
    }catch(e){status.textContent=e.message;}
    finally{writing=false;shell.inert=false;}
  }
  async function load(id){
    if(writing)return;
    const token=++request;
    try{
      const data=await ctx.get("/ads/api/director/film_memory?"+new URLSearchParams({name:stamp.name,created:stamp.created,id}));
      if(!active()||request!==token)return;
      if(data.rev!==stamp.rev||data.created!==stamp.created||data.current.id!==id)
        throw Error("The film changed. Reopen Film memory.");
      draw(data);
    }catch(e){if(token===request&&active())shell.replaceChildren(small(e.message));}
  }
  function draw({current:m,order}){
    const selector=h("select",{"aria-label":"Film memory shot",onchange:e=>load(e.target.value)},
      order.map(x=>h("option",{value:x.id,selected:m.id===x.id},x.id+" · "+x.title)));
    const view=row("fm-view");
    const nav=row("fm-tabs",tabs.map(name=>h("button",{type:"button","aria-pressed":String(name===page),
      onclick:()=>{if(!writing){page=name;draw({current:m,order});}}},name)));
    shell.replaceChildren(row("fm-head",selector,btn("Open shot",{quiet:true,onclick:()=>go("shot",m.id)})),nav,view);
    const jump=(sid,label)=>btn(label||sid,{quiet:true,onclick:()=>load(sid)});
    if(page!=="Decisions"&&Object.keys(m.decisions).length)view.append(group("Decisions in effect",
      Object.entries(m.decisions).map(([k,v])=>small(k+" · "+v))));
    const trace=x=>h("details",{},h("summary",{},x.shots.length+" linked shot"+(x.shots.length===1?"":"s")),
      row("dc-row",x.shots.map(s=>jump(s))));
    if(page==="Story"){
      if(m.treatment&&Object.keys(m.treatment).length){
        const changes=m.treatment_changes||{};
        const names={film_intent:"Film intent",scene_turn:"Scene turn",shot_purpose:"Shot purpose",opening_hook:"Opening hook",look:"Look",framing:"Framing",camera:"Camera",music:"Music"};
        Object.assign(names,{treatment_name:"Selected look",wardrobe:"Wardrobe",set_design:"Set design",
          art_intent:"Creative intent",motif:"Visual motif",texture:"Surface texture",
          composition:"Composition",lighting:"Scene lighting",performance:"Performance",palette:"Palette"});
        const keys=Object.keys(names).filter(k=>m.treatment[k]||Object.hasOwn(changes,k));
        view.append(h("details",{open:!!Object.keys(changes).length},
          h("summary",{},"Director’s treatment"+(m.treatment_version?" · compared with v"+m.treatment_version:"")),
          row("fm-view",keys.map(k=>group(names[k],small(m.treatment[k]||"No longer specified"),
            Object.hasOwn(changes,k)?small("At render · "+(changes[k]||"Unspecified")):null)),
            m.treatment_version?small("Compares production notes. Use the still review to check visible details."):null)));
      }
      view.append(group(together(["Scene "+m.scene,m.scene_title,m.transition!=="continuous"&&m.transition]),
        small(m.turn||m.purpose||"No story beat recorded."),m.purpose&&m.turn?small(m.purpose):null),
        group("Opening",small(m.opening||"No opening recorded."),...m.links.map(small)),
        group("Exit",small(m.exit||"No exit recorded.")));
      for(const x of m.neighbors)view.append(row("fm-neighbor",jump(x.id),small(x.position+" · "+x.text)));
      if(m.arc.length)view.append(h("details",{open:!!m.emotion.length},
        h("summary",{},"Performance across shots"),m.arc.map(x=>row("fm-neighbor",jump(x.id),small(together(x.cues))))));
    }else if(page==="Continuity"){
      if(!m.cast.length&&!m.props.length&&!m.places.length)view.append(small("No Library links in this shot."));
      for(const x of [...m.props,...m.cast,...m.places]){
        view.append(group(x.name,small(together([x.approved?"Approved v"+x.approved:"No approved design",
          x.opening?"Opening":"Later entrance",x.height&&x.height+" cm",x.side&&"Frame "+x.side])),
          x.grip?small(x.grip):null,x.state?small((x.origin?"From "+x.origin+" · ":"")+x.state):null,
          x.traits?small(x.traits):null,x.landmarks?small(x.landmarks):null,x.view?small(x.view):null,
          visualState(ctx,m,x,jump,drafts,saveState),
          (x.transfers||[]).map(t=>row("fm-neighbor",jump(t.id),small("Planned handoff · "+t.text))),trace(x)));
      }
    }else{
      const notice=h("small",{role:"status"});
      const field=h("textarea",{rows:3,maxlength:240,"aria-label":"Creative decision",placeholder:"What should the Director remember?"});
      const scope=h("select",{"aria-label":"Apply decision to"},["shot","scene","film"].map((k,i)=>
        h("option",{value:k,selected:k===turn.scope},[m.id,"Scene "+m.scene,"Entire film"][i])));
      scope.value=turn.scope;
      const key=()=>scope.value==="film"?"film":scope.value==="scene"?"scene/"+m.scene:"shot/"+m.id;
      const existing=()=>m.decisions[scope.value]||"";
      const change=()=>{
        const proposal=m.id===turn.shot&&turn.scope===scope.value&&turn.draft;
        field.value=drafts.get(key())??(proposal||existing());
        notice.textContent=existing()?"Saved · "+existing():"One decision per scope. Delete the text and save to clear it.";
      };
      scope.addEventListener("change",change);
      field.addEventListener("input",()=>drafts.set(key(),field.value));
      change();
      const save=btn("Save decision",{main:true,onclick:async()=>{
        if(writing||!active())return;
        const note=field.value.trim();
        if(note===existing()){notice.textContent="The decision is unchanged.";return;}
        if(note.length>240){notice.textContent="Keep the decision within 240 characters.";return;}
        writing=true;shell.inert=true;
        try{
          await ctx.post("/ads/api/director/film_memory",{...stamp,id:m.id,scope:scope.value,note});
          await saved(note?"Decision saved.":"Decision cleared.");
        }catch(e){notice.textContent=e.message;}
        finally{writing=false;shell.inert=false;}
      }});
      view.append(group("Creative direction",scope,notice,field,small("Saved with this project. Direct shots shares relevant notes with your chosen AI. Existing images and takes stay unchanged."),row("dc-row",save)));
      for(const x of m.corrections)view.append(small(x));
    }
    shell.scrollIntoView?.({block:"start"});
  }
  load(turn.shot);
  return shell;
}
