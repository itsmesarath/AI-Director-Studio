import {h,btn,icon} from "./ui.js";
import {scriptDraft,planScript} from "./story.js";
import {inspectionControls,evidenceStrip,inspectionActions} from "./visual_director.js";
import {dotAvatar,markPicker,markButton,qualityDetails} from "./director_mark.js";
import {workCard,correctionCard,memoryControls} from "./agent_controls.js";
import {tidelandsCard} from "./tidelands.js";
import {blenderCard} from "./blender_stage.js";
import {filmMemory} from "./film_memory.js";
import {sceneMemory,depthDraft,sequenceMatch} from "./quality_loop.js";
import {artDirection} from "./art_direction.js";
import {visualDevelopment} from "./visual_development.js";
import {characterIdentity} from "./character_identity.js";
import {bake,encode,defaults} from "./grade_logic.js";

const key=S=>JSON.stringify(["ads.conversation.v1",S.name,S.data.project.created]);
const fallback=new Map();
export function conversationState(S){
  const k=key(S);
  try{
    const v=fallback.get(k)??JSON.parse(localStorage.getItem(k));
    if(Array.isArray(v?.turns))return v;
  }catch{}
  return {turns:[],preset:false};
}
function store(k,state){
  try{
    if(state.turns.length||state.preset||state.directorMode)localStorage.setItem(k,JSON.stringify(state));
    else localStorage.removeItem(k);
    fallback.delete(k);
  }catch{fallback.set(k,state);}
}
const routes={direction:"Direct every shot",references:"Check reference links",repair:"Open continuity repair",
  quality:"Open final quality check",produce:"Review production settings",sound:"Open Sound Studio",cut:"Open cut"};
const box=(cls,...kids)=>h("div",{cls},kids);
const hint=t=>h("small",{},t);
const tag=t=>h("strong",{cls:"dc-tag"},t);

export function askDirector(ctx,linked,open){
  const {S}=ctx, d=S.data, p=d.project, name=S.name, visit=S.visit, k=key(S);
  const state=conversationState(S), fresh=!Object.keys(p.shots).length;
  const stamp={name,created:p.created,rev:p.rev};
  const cinemaShot=()=>p.scenes.flatMap(sc=>sc.shots).find(id=>p.shots[id]?.motion_id)||p.scenes.flatMap(sc=>sc.shots)[0];
  const same=r=>r?.created===stamp.created&&r.rev===stamp.rev;
  let busy=false;
  const model=d.local_model||"Ollama";
  const list=box("dc-thread ads-scroll");
  const input=h("textarea",{rows:3,maxlength:2000,"aria-label":"Message the Director",
    placeholder:fresh?"Describe your film or refine the brief…":"Ask me to check a shot, improve a still or run a film audit…"});
  const status=h("small",{role:"status",cls:"dc-status grow"});
  const send=btn("Send",{main:true,icon:"right",onclick:submit});
  const inspection=inspectionControls(S,input,update);
  const installed=d.director_models||{};
  const modes={studio:model+" · Local"};
  const profiles=d.director_profiles||[];
  for(const name of profiles)if(name!==model)modes[name]=name+" · Local";
  if(installed.nemotron||installed.sabi)modes.team="Multi-model · Local";
  if(installed.sabi)modes.sabi="Sabi-Noema 1.5 · Local";
  modes.qwen4="Qwen 4 · Next message";
  const trial=h("option",{value:"qwen4"},modes.qwen4);
  const picker=h("select",{"aria-label":"Director model",style:{width:"auto",maxWidth:"100%"}},
    Object.entries(modes).map(([v,label])=>v==="qwen4"?trial:h("option",{value:v},label)));
  const savedMode=()=>["team","sabi",...profiles].includes(state.directorMode)&&modes[state.directorMode]?state.directorMode:"studio";
  picker.value=savedMode();
  const role=hint("");
  function describe(){
    inspection?.team(picker.value==="team"&&!!installed.sabi);
    role.textContent=picker.value==="team"?[installed.nemotron?"Nemotron selects checks":null,
      installed.sabi?"Sabi handles deeper questions":null,model+" handles quick replies and images"].filter(Boolean).join(" · "):
      picker.value==="sabi"?"Text and image review · Slower on shared GPU memory":
      picker.value==="qwen4"?"One text request only":
      profiles.includes(picker.value)?"This model handles chat and inspections. Repair jobs use Local intelligence.":
      model==="Adaptive Director"?"SmolSwarm × 4 for direction · Muse for images":"Enter to send · Shift + Enter for a new line";
  }
  picker.addEventListener("change",()=>{
    if(picker.value!=="qwen4"){
      state.directorMode=picker.value==="studio"?null:picker.value;
      store(k,state);
    }
    describe();
  });
  describe();
  const previews=new WeakMap();
  const clear=btn("Clear chat",{quiet:true,onclick:()=>{state.turns=[];store(k,state);draw();input.focus();}});
  const reset=btn("Remove Director preset",{quiet:true,onclick:()=>{
    state.preset=false;store(k,state);reset.remove();update("Command Center will use your production settings.");
  }});
  const lesson=(operation,more={})=>ctx.post("/ads/api/director/learning",{...stamp,operation,...more});
  function learning(){
    const pane=box("ads-settings mc-list",hint("Reading ratings…"));
    const popup=ctx.dialog("Director learning",pane,[btn("Close",{onclick:()=>popup.remove()})],{stay:true});
    async function show(operation){
      try{
        const {learning:l}=await lesson(operation);
        if(operation!=="view"){
          for(const r of state.turns){
            delete r.learning;
            if(r.critic){delete r.critic.token;delete r.critic.saved;}
          }
          store(k,state);
          if(here())draw();
        }
        const score=([good,total])=>total?good+" of "+total+" helpful":"Unrated";
        const marks=l.critic||[];
        const forget=btn("Forget ratings",{disabled:!l.items.length&&!marks.length,onclick:()=>{
          forget.replaceWith(btn("Confirm clear for this film",{onclick:()=>show("forget")}));
        }});
        const clearCritic=btn("Forget visual preferences",{quiet:true,onclick:()=>{
          clearCritic.replaceWith(btn("Confirm clear visual preferences",{onclick:()=>show("forget_critic")}));
        }});
        const shared=l.shared||[];
        const saveDefaults=btn("Use priorities across films",{quiet:true,onclick:()=>{
          saveDefaults.replaceWith(btn("Confirm replacing Studio priorities",{onclick:()=>show("save_priorities")}));
        }});
        pane.replaceChildren(
          h("p",{cls:"t-body"},"Rate a reply to guide the next similar request in this film. After a miss, the Director tries a focused check and compares its ratings with the standard approach."),
          hint("Only the last 20 ratings per topic are used. Learning saves no message text and runs no extra AI calls."),
          ...(l.film_paused?[hint("Continuity learning is paused for this film. Resume it before rating replies.")]:[]),
          box("ads-prow",btn(l.paused?"Resume learning":"Pause learning",{onclick:()=>show(l.paused?"resume":"pause")}),forget),
          ...(marks.length?[box("ads-prov",h("strong",{},"Visual preferences · "+marks.length),
            hint("The critic uses the last 20 ratings for each type of detail in this film. You can change a rating in the shot comparison."),
            ...marks.map(m=>hint(m.shot+" · v"+m.n+" · "+(m.choice==="prefer"?"Prefer":"Avoid")+" · "+m.reason)),clearCritic)]:[]),
          ...(shared.length||marks.some(m=>m.trait!=="overall")?[box("ads-prov",h("strong",{},"Studio priorities"),
            hint("Optionally reuse trait counts on this computer when a design has no local priorities. Images, version choices and film names stay in the film."),
            ...shared.map(t=>hint(t)),
            marks.some(m=>m.trait!=="overall")&&!l.paused&&!l.film_paused?saveDefaults:null,
            shared.length?btn("Clear Studio priorities",{quiet:true,onclick:()=>show("clear_priorities")}):null)]:[]),
          ...l.items.map(x=>box("ads-prov",h("strong",{},x.label+" · "+(l.paused||l.film_paused?"Paused":"Next · "+x.mode)),
            hint("Standard · "+score(x.scores.standard)+" / Focused · "+score(x.scores.focused)),hint(x.guide))));
      }catch(e){pane.replaceChildren(hint(e.message));}
    }
    show("view");
  }
  function criticRating(r){
    const c=r.critic;
    if(!c.memory)return null;
    const refresh=btn("Run critic again",{onclick:()=>submit("Visual critic "+r.shot)});
    if(!c.token)return box("dc-row",hint("Run a new comparison to check your current learning settings."),refresh);
    const select=(label,items)=>h("select",{"aria-label":label,title:label,style:{width:"auto",maxWidth:"100%"}},
      items.map(([value,text])=>h("option",{value},text)));
    const frame=select("Version to rate",c.rows.map(row=>[String(row.n),"v"+row.n]));
    const trait=select("What matters",c.memory.options.map(x=>[x.key,x.label]));
    const flags=c.saved||c.rows.filter(row=>row.preference).map(row=>({n:row.n,choice:row.preference,reason:row.reason}));
    const note=hint(""),actions=box("dc-row");
    const preference=()=>flags.find(x=>x.n===Number(frame.value));
    const sync=()=>{
      const currentVote=preference();
      trait.value=currentVote?.reason||"overall";
      undo.hidden=!currentVote;
      note.textContent=currentVote?"Saved for v"+frame.value+" · "+(currentVote.choice==="prefer"?"Prefer":"Avoid"):
        "Choose a reason to guide checks on the same design, or keep this preference on one version.";
    };
    async function save(choice){
      if(busy||!current())return;
      const n=Number(frame.value),reason=trait.value;
      busy=true;update("Saving visual preference…");frame.disabled=trait.disabled=true;
      try{
        const {learning:l}=await lesson("critic",{token:c.token,n,choice,reason});
        if(!here())return;
        const saved=l.critic.filter(x=>x.shot===r.shot&&c.rows.some(row=>row.n===x.n))
          .map(x=>({...x,reason:x.trait}));
        flags.splice(0,flags.length,...saved);
        c.saved=[...flags];store(k,state);sync();
        note.textContent=(choice==="undo"?"Rating removed. ":"Preference saved. ")+"Run the critic again to refresh the ranking.";
      }catch(e){note.textContent=e.message;}
      finally{busy=false;frame.disabled=trait.disabled=false;if(here())update();}
    }
    const undo=btn("Undo rating",{quiet:true,onclick:()=>save("undo")});
    frame.value=String(c.rows[0].n);
    frame.addEventListener("change",sync);sync();
    actions.append(btn("Prefer",{onclick:()=>save("prefer")}),btn("Avoid",{onclick:()=>save("avoid")}),undo,refresh);
    return box("dc-evidence",tag("Teach the critic"),box("dc-row",frame,trait),actions,note,
      hint("Applies to this film. Ratings never approve a draft or change the cut."));
  }
  function rating(r){
    if(!r.learning||!same(r))return null;
    if(r.rated)return hint("Rating saved · "+r.learning.label);
    const row=box("dc-row");
    async function rate(helpful){
      row.replaceChildren(hint("Saving…"));
      try{
        await lesson("rate",{token:r.learning.token,helpful});
        r.rated=true;store(k,state);
        row.replaceChildren(hint("Rating saved · "+r.learning.label));
      }catch(e){row.replaceChildren(hint(e.message));}
    }
    row.append(hint(r.learning.label+" · "+r.learning.mode),
      btn("Helpful",{quiet:true,onclick:()=>rate(true)}),btn("Missed it",{quiet:true,onclick:()=>rate(false)}));
    return row;
  }
  function develop(idea="",notes=""){
    if(current()&&!busy)visualDevelopment(ctx,idea,notes,()=>modal.remove());
  }
  function tools(){
    if(!current()||busy)return;
    const groups=[
      ["Develop",["Story","Look and places","Library","Library batch","Cast","Creative Director","Assistant"]],
      ["Stage",["Board","Studio","Storyboard","Previsualization","Camera & performance","Continuity","Match frames"]],
      ["Produce",["Production","Render plan","Render queue","Review","Repair","Retakes"]],
      ["Finish",["Cut","Sound Studio","Film QC","Post-production"]],
      ["Setup",["Model Center","Settings"]]
    ];
    const visit=fn=>()=>{popup.remove();fn();};
    const pane=box("art-board ads-scroll",box("dc-row",
      btn(fresh?"Make a film from scratch":"Compare three looks",{main:true,onclick:visit(()=>develop())}),
      btn("Character Identity",{onclick:visit(()=>characterIdentity(ctx))}),
      btn("Video profiles",{onclick:visit(()=>submit("List video profiles"))}),
      !fresh?btn("3D reference video",{onclick:visit(()=>prompt("Build a 3D reference video for LTX-2.5 using "+p.scenes.flatMap(sc=>sc.shots).slice(0,4).join(", ")))}):null,
      !fresh?btn("Art direction",{onclick:visit(()=>artDirection(ctx,"",()=>modal.remove()))}):null,
      !fresh?btn("Creative supervision",{onclick:visit(()=>go("creativeReview"))}):null,
      !fresh?btn("Coastal motion",{onclick:visit(()=>prompt("Render "+p.scenes.flatMap(sc=>sc.shots)[0]+" with Tidelands 3D"))}):null,
      !fresh?btn("Blender motion",{onclick:visit(()=>prompt("Open Blender Stage for "+p.scenes.flatMap(sc=>sc.shots)[0]))}):null,
      !fresh?btn("Character motion",{onclick:visit(()=>prompt("Open 3D Character Studio for "+p.scenes.flatMap(sc=>sc.shots)[0]))}):null,
      !fresh?btn("Animate with H3",{onclick:visit(()=>prompt("Animate "+cinemaShot()+" with H3"))}):null,
      !fresh?btn("AnimCode",{onclick:visit(()=>{modal.remove();ctx.setTab("animcode");})}):null,
      !fresh?btn("Direct every shot",{onclick:visit(()=>go("direction"))}):null,
      !fresh?btn("Produce film",{onclick:visit(()=>go("produce",null,{director:true}))}):null),
      groups.map(([title,items])=>box("art-section",tag(title),box("dc-row",items.map(panel=>
        btn(panel,{disabled:fresh&&!["Story","Look and places","Library","Settings","Model Center","Render queue"].includes(panel),
          onclick:visit(()=>go("panel",null,{panel}))}))))));
    const popup=ctx.dialog("Director tools",pane,[btn("Close",{onclick:()=>popup.remove()})],{stay:true});
  }
  const body=box("dc-body",box("dc-bar",box("dc-model",dotAvatar(),hint("Local Director")),btn("Tools",{quiet:true,onclick:tools}),markPicker(ctx,()=>input.value),inspection?.toggle,inspection?.report,state.preset?reset:null,btn("Learning",{quiet:true,onclick:learning}),clear),
    list,box("dc-compose",inspection?.fields,input,box("dc-row",picker,role)));
  const modal=ctx.dialog("Ask Director",body,[status,btn("Close",{onclick:()=>modal.remove()}),send],{stay:true});
  const here=()=>modal.isConnected&&S.name===name&&S.visit===visit;
  const current=()=>{
    if(!here())return false;
    if(same(S.data?.project))return true;
    modal.remove();ctx.toast("Film updated. Ask the Director again.");return false;
  };
  function update(text=""){
    status.textContent=text||(fallback.has(k)?"Chat available for this session only.":"Local checks run here. You confirm renders and changes.");
    send.disabled=busy||(!input.value.trim()&&!inspection?.active());
    inspection?.lock(busy);
    input.disabled=busy;
    picker.disabled=busy;
    trial.disabled=!!inspection?.active();
    if(trial.disabled&&picker.value==="qwen4"){picker.value=savedMode();describe();}
    clear.disabled=busy||!state.turns.length;
    reset.disabled=busy;
    for(const b of list.querySelectorAll("button"))b.disabled=busy;
  }
  function prompt(text){input.value=text;update();input.focus();}
  const go=(dest,id,options)=>{if(current()&&!busy){modal.remove();open(dest,id,options);}};
  async function apply(r,plan){
    if(!current()||busy||!same(r))return;
    if(r.brief&&(!fresh||S.data.story_blocked||S.data.plan_waiting||S.data.planning)){
      update("Review the existing plan in Story first.");return;
    }
    busy=true;update("Applying your selection…");
    try{
      if(r.style)await ctx.post("/ads/api/project/words",{...stamp,direct_style:true,look_style:r.style});
      if(!here())return;
      if(r.brief){
        const draft=scriptDraft(S,r.brief);
        r.applied=true;
        state.preset=r.director===true;
        store(k,state);
        if(draft.temporary)ctx.toast("Draft saved in memory. Copy it before closing.");
      }
      modal.remove();
      if(r.style)await ctx.reload();else ctx.render();
      if(S.name!==name||S.visit!==visit||S.data.project.created!==p.created)return;
      if(plan&&(!r.style||S.data.project.settings?.style===r.style))await planScript(ctx,r.brief);
      else if(plan)ctx.toast("Refresh and check your style before planning.");
    }catch(e){if(here()){busy=false;update(e.message);}}
  }
  async function run(action,fields){
    if(busy||!current())return;
    busy=true;update("Checking the project and queue…");
    try{
      const data=await ctx.post("/ads/api/director/"+action,{...stamp,...fields});
      if(!here())return;
      const r=state.turns.at(-1);
      if(action==="start"){
        S.data.production=data.job;
        r.work={started:data.job.started,status:"running",total:data.job.rows.length,done:data.job.rows.filter(x=>x.state==="approved").length,message:"Production started. You can close this window."};
        r.reply="Production started for "+p.title+".";
        delete r.film_key;
      }else{
        r.reply="Queued a new draft take for "+r.shot+". Once it finishes, ask “Check motion correction "+r.shot+"” to inspect three samples. Your existing take is unchanged.";
        delete r.change;
        r.panel="Render queue";
      }
      store(k,state);busy=false;draw();ctx.watchRuns();
    }catch(e){if(here()){busy=false;update(e.message);}}
  }
  function completed(job,change){
    if(S.name!==name||S.data.project.created!==stamp.created)return;
    const data=conversationState(S);
    data.turns=[...data.turns,{action:"agent",tool:"correction_review",message:change,change,
      reply:job.message+(job.checked_change?.evidence?" "+job.checked_change.evidence:""),source:"still",
      shot:job.id,version:job.n,sha256:job.sha256,created:job.created,rev:job.rev}].slice(-8);
    store(k,data);
  }
  async function editCut(r){
    if(!current()||busy)return;
    busy=true;update("Applying the reviewed edit…");
    try{
      const body={...stamp,id:r.shot},e=r.edit;
      if(r.tool==="sound_cue"){
        const {render}=await ctx.post("/ads/api/sound/render",{...body,kind:e.kind,preset:e.preset,tempo:e.tempo,seconds:e.seconds});
        if(!current())return;
        await ctx.post("/ads/api/sound/add",{...body,key:render.key,offset:e.offset});
      }else if(r.tool==="clip_gain"){
        await ctx.post("/ads/api/director/level",{...body,db:e.db});
      }else{
        if(r.tool==="grade_clip"){
          const settings={...defaults,...e.grade};
          body.grade={...settings,lut:encode(bake(settings))};body.scope="clip";
        }else if(r.tool==="camera_edit")body.camera=e.camera;
        else if(r.tool==="trim_clip"){body.in=e.in;body.out=e.out;}
        else throw Error("Unknown edit.");
        await ctx.post("/ads/api/cut/timeline",body);
      }
      if(!here())return;
      modal.remove();await ctx.reload();ctx.toast(r.shot+" updated. Review the cut before exporting.");
    }catch(e){if(here()){busy=false;update(e.message);}}
  }
  function controls(r){
    if(r.applied)return hint("Brief copied to Story. You can edit it there.");
    if(r.work?.status==="running"&&r.created===stamp.created)return workCard(ctx,stamp,r.work,here);
    if(!same(r))return hint("Film updated. Ask again for the current version.");
    if(r.video_profiles?.length){
      const ids=p.scenes.flatMap(sc=>sc.shots).slice(0,4);
      const starter=name=>"Draft a video prompt for "+name+
        (ids.length ? " using "+(name==="LTX-2.5" ? ids.join(", ") : ids[0]) : "")+". ";
      return box("dc-row",r.video_profiles.map(name=>btn(name,{onclick:()=>{
        const previous=r.video_profiles.map(starter).find(prefix=>input.value.startsWith(prefix));
        prompt(starter(name)+input.value.slice(previous?.length||0));
      }})));
    }
    if(r.film_key)return box("dc-work",hint("Uses the current plan and output settings. This can run for hours. Automatic approvals and export are enabled."),
      box("dc-row",btn("Start autonomous production",{main:true,onclick:()=>run("start",{film_key:r.film_key,confirm:"START_AGENT_FILM"})}),
        btn("Adjust settings",{onclick:()=>go("produce",null,{director:true})})));
    if(r.work)return box("dc-row",btn("Review production",{onclick:()=>go("produce",null,{director:true})}),
      r.work.id&&inspection?.has(r.work.id)?btn("Report issue",{onclick:()=>inspection.correct(r.work.id,r.work.n,r.work.kind==="clip"?"clip":"still")}):null);
    if(r.action==="brief"&&fresh&&r.brief){
      if(S.data.plan_waiting||S.data.planning||S.data.story_blocked)
        return btn("Open Story",{onclick:()=>go("story")});
      return box("dc-decision",
        hint([r.style_name||"Keep current look",r.director?"Director preset · Local checks and targeted retries":"Current production settings"].join(" · ")),
        hint("Replaces the working brief"+(r.style?" and saves this style":"")+". Review planning costs before sending the brief."),
        box("dc-row",btn("Use brief",{onclick:()=>apply(r,false)}),
          btn("Use brief & review planning",{onclick:()=>apply(r,true)}),
          btn("Develop & produce",{main:true,onclick:()=>develop(r.brief,r.style_name||"")})));
    }
    if(r.tool==="visual_critic"&&r.critic){
      const versions=p.shots[r.shot]?.still?.versions||[];
      if(r.critic.rows.some(row=>!versions.some(v=>v.n===row.n&&v.sha256===row.sha256&&v.status!=="rejected")))
        return hint("These versions changed. Run the critic again.");
      return box("dc-decision",box("dc-row",r.critic.rows.map(row=>btn("Open still v"+row.n,
        {main:row.n===r.critic.selected,onclick:()=>go("shot",r.shot,{version:row.n})}))),criticRating(r));
    }
    if((r.action==="agent"&&r.tool==="evidence_repair")||(r.action==="inspect"&&r.panel?.evidence)){
      const sh=p.shots[r.shot];
      if(!sh)return null;
      const selection=r.selection||{versions:r.panel.versions,item:r.reference};
      const views=r.action==="inspect"?inspectionActions(r,go):null;
      const eligible=selection.versions.includes(sh.still?.approved)&&selection.versions.some(n=>
        sh.still.versions.some(v=>v.n===n&&v.status==="draft"));
      if(!eligible)return views;
      const plan=btn("Plan evidence repair",{main:true,onclick:async e=>{
        if(busy||!current())return;
        const button=e.currentTarget;
        busy=true;
        try{
          update("Measuring the draft and checking protected regions…");
          button.disabled=true;
          const data=await ctx.post("/ads/api/quality/location",{...stamp,id:r.shot,op:"evidence",selection});
          if(current())await depthDraft(ctx,sh,(id,version)=>open("shot",id,{version}),modal,true,{...data,evidence:true});
        }catch(error){ctx.toast(error.message);}
        finally{busy=false;button.disabled=false;if(here())update();}
      }});
      const compare=btn("Compare repairs",{onclick:()=>submit("Visual critic "+r.shot)});
      return box("dc-decision",views,box("dc-row",plan,compare),hint("Compare saved repairs or review the mask before making a new draft."));
    }
    if(r.action==="inspect"&&Object.hasOwn(p.shots,r.shot))return inspectionActions(r,go);
    if(r.action==="agent"){
      if(r.tool==="visual_quality"){
        const v=p.shots[r.shot]?.still?.versions?.find(it=>it.n===r.version&&it.sha256===r.sha);
        return box("dc-decision",qualityDetails(r.quality),
          v?markButton(ctx,"still",r.shot,v,()=>modal.remove()):null);
      }
      if(r.tool==="animcode")return btn(r.op==="program"?"Review animation code":r.op==="compose"?"Review AnimCode plan":r.op==="repair"?"Review correction":"AnimCode · "+r.op,{main:true,onclick:()=>{
        if(!current()||busy)return;
        modal.remove();
        if(S.tab!=="animcode"||S.page)ctx.setTab("animcode");
        S.root.querySelector(".ac-work")?.acceptDirection(r);
      }});
      if(r.tool==="ltx_reference")return btn(r.blocked?"Review LTX settings":"Build & review 3D reference",{main:true,onclick:async()=>{
        if(!current()||busy)return;
        const {openGuidedClip}=await import("./shot.js");
        if(!current())return;
        modal.remove();await openGuidedClip(ctx,r.shot,r);
      }});
      if(r.tool==="cinematic_render"||r.tool==="blender_guides")return btn("Review H3 clip",{main:true,onclick:async()=>{
        if(!current()||busy)return;
        const {openGuidedClip}=await import("./shot.js");
        if(!current())return;
        modal.remove();await openGuidedClip(ctx,r.shot);
      }});
      if(r.tool==="blender_status"&&r.token)return btn("Stop Blender render",{onclick:async()=>{
        if(!current()||busy)return;
        try{await ctx.post("/ads/api/director/blender_run",{...stamp,op:"stop",token:r.token});update("Stop requested.");}
        catch(error){ctx.toast(error.message);}
      }});
      if(r.tool==="blender_stage")return blenderCard(ctx,stamp,r,{
        current,here,lock(on,text){busy=on;update(text);},
        done:async message=>{
          if(!here())return;
          modal.remove();await ctx.reload();ctx.toast(message);
        }
      });
      if(r.tool==="render_3d")return tidelandsCard(ctx,stamp,r,{
        current,here,lock(on,text){busy=on;update(text);},
        done:async message=>{
          if(!here())return;
          modal.remove();await ctx.reload();ctx.toast(message);
        }
      });
      if(r.tool==="creative_supervision")return btn("Review openings",{main:true,onclick:()=>go("creativeReview")});
      if(r.edit)return box("dc-row",btn(r.tool==="sound_cue"?"Create & add cue":"Apply clip edit",
        {main:true,onclick:()=>editCut(r)}),btn("Open cut",{onclick:()=>go("cut")}));
      if(r.tool==="character_identity")return btn("Open Character Identity",{main:true,
        onclick:()=>{if(current())characterIdentity(ctx,r.character);}});
      if(r.tool==="visual_development")return btn("Open visual development",{main:true,
        onclick:()=>develop(r.idea||"",r.notes||"")});
      if(r.tool==="art_direction")return btn("Review art direction",{main:true,
        onclick:()=>{if(current())artDirection(ctx,r.notes||"",()=>modal.remove());}});
      if(r.tool==="film_memory")return filmMemory(ctx,stamp,r,go,here,async message=>{
        if(here())modal.remove();
        if(S.name===name&&S.data.project.created===stamp.created){await ctx.reload();ctx.toast(message);}
      });
      if(r.tool==="memory")return memoryControls(ctx,stamp,r.checks);
      if(["sequence_match","character_regions","garment_fit"].includes(r.tool))return btn(r.tool==="garment_fit"?"Check fit":r.tool==="sequence_match"?"Match sequence":"Compare character",{main:true,onclick:async e=>{
        if(!current())return;
        const button=e.currentTarget;
        button.disabled=true;
        try{await sequenceMatch(ctx,p.shots[r.shot],(id,version)=>open("shot",id,{version}),modal,r.tool==="garment_fit"?"fit":r.tool==="character_regions"?"character":"sequence");}
        catch(e){ctx.toast(e.message);}
        finally{button.disabled=false;}
      }});
      if(r.tool==="depth_regeneration"||r.tool==="adaptive_depth")return btn(r.tool==="adaptive_depth"?"Review 3D correction":"Review 3D draft",{main:true,onclick:async()=>{
        if(!current())return;
        try{await depthDraft(ctx,p.shots[r.shot],(id,version)=>open("shot",id,{version}),modal,r.tool==="adaptive_depth");}
        catch(e){ctx.toast(e.message);}
      }});
      if(r.tool==="scene_memory")return btn(r.build?"Build 3D memory":"Open 3D memory",{main:true,
        onclick:()=>{if(current()){modal.remove();sceneMemory(ctx,p.shots[r.shot],(id,version)=>open("shot",id,{version}),r.build);}}});
      if(r.tool==="motion_check")return box("dc-row",
        btn("Review take "+r.version,{main:true,onclick:()=>go("reviewTake",r.shot,{version:r.version})}),
        btn("Report another issue",{onclick:()=>inspection?.correct(r.shot,r.version,"clip")}));
      if(r.panel)return btn("Open "+r.panel,{onclick:()=>go("panel",r.shot,{panel:r.panel})});
      if(!Object.hasOwn(p.shots,r.shot))return null;
      if(r.tool==="correct_issue")return correctionCard(ctx,stamp,r,go,run,completed);
      return box("dc-row",
        r.strategy||r.review?btn(r.refine?"Plan refinement":r.autoGuide?"Plan spatial edit":r.strategy==="spatial"?"Open spatial edit":r.strategy==="optimize"?"Review optimization":r.strategy==="generate"?"Review generation":"Review image loop",{main:true,
          onclick:()=>go("imageLoop",r.shot,{version:r.version,sha256:r.sha256,strategy:r.strategy||"smart",
            ...(r.refine&&!r.autoGuide?{feedback:{guide:r.memoryGuide,refine:true,change:r.note,...(r.cross?{cross:r.cross}:{})}}:
              r.autoGuide?{feedback:{auto:true,change:r.note,...(r.refine?{refine:true}:{})}}:{})})}):null,
        r.tool==="correction_review"?btn("Report another issue",{onclick:()=>inspection?.correct(r.shot,r.version,"still")}):
          r.change?btn("Prepare edit",{main:true,onclick:()=>go("stillEdit",r.shot,{version:r.version,idea:{text:r.change,refs:[],detail:false}})}):null,
        btn("Open "+r.shot+(r.version?" · v"+r.version:""),{onclick:()=>go("shot",r.shot,{version:r.version})}));
    }
    if(r.action==="shot"&&Object.hasOwn(p.shots,r.shot))return box("dc-row",
      btn("Open "+r.shot,{onclick:()=>go("shot",r.shot)}),
      inspection?.has(r.shot)?btn("Inspect "+r.shot,{onclick:()=>inspection.enable(r.shot)}):null);
    if(r.action==="style")return r.style?
      box("dc-decision",hint("Changes the look for future renders. Existing pictures stay as they are."),
        btn("Apply "+r.style_name,{onclick:()=>apply(r,false)})):
      btn("Choose style",{onclick:()=>go("look")});
    if(Object.hasOwn(routes,r.action))return box("dc-decision",
      r.director?hint("Director preset · Local checks and targeted retries"):null,
      btn(routes[r.action],{onclick:()=>go(r.action,null,{director:r.director===true})}));
    return null;
  }
  function draw(){
    list.replaceChildren();
    if(!state.turns.length){
      const samples=fresh?[
        ["Rainy short film","Make a three-minute rainy-day film. Keep the characters consistent, use watercolour animation, and automatically repair continuity problems before exporting."],
        ["Refine my brief","Refine my brief into a film with a clear turning point and a visual ending. Preserve the running time and sound direction."]]:
        [["Art direction","Art direction"],["Film memory","Film memory"],
         ["Coastal motion","Render "+p.scenes.flatMap(sc=>sc.shots)[0]+" with Tidelands 3D"],
         ["Blender motion","Open Blender Stage for "+p.scenes.flatMap(sc=>sc.shots)[0]],
         ["Character motion","Open 3D Character Studio for "+p.scenes.flatMap(sc=>sc.shots)[0]],
         ["Animate with H3","Animate "+cinemaShot()+" with H3"],
         ["Audit references","Audit all the reference links in this film."],
         ["Improve a still","Improve the still for "+p.scenes.flatMap(sc=>sc.shots)[0]+" and compare the drafts."],
         ["Check delivery","Is this film ready for delivery? Explain any open export findings."],
         ["Diagnose production","Diagnose production"],
         ["Director memory","Director memory"],
         ["Creative supervision","Creative supervision"],
         ["Edit a clip","Add a slow 8% push-in to "+p.scenes.flatMap(sc=>sc.shots)[0]+" in the cut."],
         ["Produce film","Produce my film."]];
      list.append(box("dc-welcome",icon("aperture",28),
        h("strong",{},fresh?"What film do you want to make?":"What would you like to check?"),
        hint(fresh?"Describe a story, length, look and sound. Refine the proposal here before planning.":
          "Ask me to produce the film or type “Check visual quality S01” to inspect an approved still. Circle a problem to repair a detail."),
        box("dc-row",btn(fresh?"Make a film from scratch":"Compare three looks",{onclick:()=>develop()}),
          samples.map(([label,text])=>btn(label,{onclick:()=>prompt(text)})))));
    }
    state.turns.forEach((r,i)=>{
      const last=i===state.turns.length-1;
      list.append(box("dc-user",r.message),box("dc-reply",tag(r.video_profile|| (r.action==="inspect"?"Visual review":r.action==="agent"?"Director · "+r.tool.replaceAll("_"," "):"Director")),
        r.action==="inspect"||r.critic?evidenceStrip(r,previews.get(r)):null,h("p",{},r.reply),
        r.routes?.length?hint([...new Set(r.routes.map(x=>x.model+" · "+x.reason+(x.seconds?" · "+x.seconds+" s":"")))].join(" / ")):null,
        r.records?.length?h("details",{cls:"dc-work"},h("summary",{},"From the film plan"),
          box("fm-view",r.records.map(hint))):null,
        r.brief?box("dc-evidence",tag("Proposed brief"),h("p",{},r.brief)):null,
        r.staging?box("dc-evidence",tag(r.shot+" · Scripted action"),r.staging.opening?hint(r.staging.opening):null,
          r.staging.motion?hint(r.staging.motion):null):null,
        last?controls(r):null,last?rating(r):null));
    });
    const last=state.turns.at(-1);
    if(last?.action==="inspect"||last?.critic)list.lastElementChild?.scrollIntoView?.({block:"start"});
    else list.scrollTop=list.scrollHeight;
    update();
  }
  async function submit(request){
    if(busy||!current())return;
    const command=typeof request==="string"?request:"";
    let inspect;
    try{if(!command)inspect=inspection?.request();}catch(e){update(e.message);return;}
    const message=command||input.value.trim()||(inspect?.alternate?"Compare both versions with the Library design and opening. Which better preserves continuity?":
      inspect?"Check the selected images against the shot direction and any reference. Suggest a precise correction for visible mismatches.":"");
    if(!message)return;
    const history=state.turns.filter(same).slice(-4);
    const lastBrief=history.slice().reverse().find(x=>x.brief);
    const prior=lastBrief?.applied?null:lastBrief;
    const draft=fresh?scriptDraft(S).text:"";
    if(!prior&&draft.length>3000){update("Use Story for a script over 3,000 characters.");return;}
    const mode=picker.value;
    if(mode==="qwen4"){picker.value=savedMode();describe();}
    busy=true;update(/^(visual critic|compare repairs)/i.test(message)?"Checking protected pixels and comparing both image orders locally…":inspect?.alternate?"Cross-checking "+inspect.shot+" locally · Two independent reviews may take a few minutes…":
      inspect?"Inspecting "+inspect.shot+" locally…":mode==="qwen4"?"Qwen 4 requested · this may take a minute…":"Thinking on "+modes[mode]+"…");
    try{
      const payload={...stamp,message,history:history.map(({message,reply,shot,source,version,change})=>
        shot?{message,reply,shot,source:source||"still",version,change}:{message,reply}),
        brief:prior?.brief||draft,style:prior?.style||p.settings?.style||"",director:prior?.director??state.preset,
        warnings:Object.fromEntries(linked.map(x=>[x.id,x.warnings.join(" · ")]))};
      if(!inspect&&/\banim\s*code\b/i.test(message))payload.animcode=S.root.querySelector(".ac-work")?.directorContext();
      if(inspect)payload[inspection.correcting()?"issue":"inspect"]=inspect;
      if(mode==="qwen4"&&!inspect)payload.agent_model="qwen4:35b-a3b";
      if(profiles.includes(mode))payload.agent_model=mode;
      if(mode==="team"||mode==="sabi")payload.director_mode=mode;
      const {proposal}=await ctx.post("/ads/api/director/conversation",payload);
      if(!current())return;
      if(!same(proposal))throw new Error("Film changed. Refresh and ask again.");
      const {images,...result}=proposal;
      const turn={...result,message};
      if(payload.issue)inspection.reset();
      if(images)previews.set(turn,images);
      state.turns=[...state.turns,turn].slice(-8);
      store(k,state);
      if(!command)input.value="";
      busy=false;draw();input.focus();
    }catch(e){if(here()){busy=false;update(e.message);input.focus();}}
  }
  input.addEventListener("input",()=>update());
  input.addEventListener("keydown",e=>{
    if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();submit();}
  });
  draw();input.focus();
  return modal;
}
