import {h, btn} from "./ui.js";

const row = (...kids) => h("div",{cls:"dir-row"},kids);
const stack = (...kids) => h("div",{cls:"dir-stack"},kids);
const note = t => h("p",{cls:"t-meta"},t);
const field = (label,control) => h("label",{cls:"snd-field"},h("span",{cls:"t-meta"},label),control);
const number = (v,min,max,step=.1) => h("input",{type:"number",value:v,min,max,step});
const text = (value,limit=400) => h("textarea",{rows:3,maxlength:limit},value);
const menu = (choices,v) => h("select",{},Object.entries(choices).map(([k,label])=>h("option",{value:k,selected:v===k},label)));
const kinds = {voice:"Voiceover",effect:"Effects",ambience:"Ambience",music:"Music",dialogue:"On-screen speech"};
const time = t => Math.floor(t/60)+":"+(t%60).toFixed(2).padStart(5,"0");
const player = (ctx, file) => h("audio",{src:ctx.media(file),controls:true,preload:"metadata","aria-label":"Listen to "+file.split("/").pop()});

export function soundStudio(ctx, shots) {
  const {S,get,post}=ctx, p=S.data.project, name=p.name;
  if (!shots.length) return stack(note("Apply a shot plan in Story to start adding sound."),btn("Open Story",{onclick:()=>ctx.setTab("story")}));
  const root = h("section",{cls:"snd-studio dir-stack"},note("Reading sound lanes…"));
  const old = S.soundDesk?.name===name ? S.soundDesk : {};
  const prefs=S.soundDesk={name,id:shots.find(s=>s.id===old.id)?.id || shots[0].id,kind:old.kind||"voice"};
  let data, suggestion, busy=false;
  const message=h("div",{role:"status",cls:"snd-message"});
  const here=()=>S.name===name && root.isConnected;
  const current=()=>shots.find(s=>s.id===prefs.id);
  const api=(action,body={})=>post("/ads/api/sound/"+action,{...body,name,rev:p.rev,created:p.created,id:prefs.id});
  async function work(label,fn) {
    if(busy) return;
    busy=true; message.textContent=label; root.setAttribute("aria-busy","true");
    const controls=[...root.querySelectorAll("button,input,textarea,select")].filter(c=>!c.disabled);
    controls.forEach(c=>c.disabled=true);
    try { await fn(); if(message.textContent===label) message.textContent=""; }
    catch(e){ message.textContent=e.message; }
    finally {busy=false;root.removeAttribute("aria-busy"); controls.forEach(c=>c.disabled=false);}
  }
  async function refresh(){ if(here()) await ctx.reload(); }
  function dialogue(sh){
    const lines=(sh.lines||[]).map(l=>({...l}));
    if(!lines.length) lines.push({speaker:"",text:"",delivery:""});
    const editor=stack();
    function draw(){
      editor.replaceChildren(...lines.map((l,i)=>{
        const who=h("input",{value:l.speaker,placeholder:"Character name",maxlength:60,oninput:e=>l.speaker=e.target.value});
        const how=h("input",{value:l.delivery||"",placeholder:"Softly, with a pause",maxlength:80,oninput:e=>l.delivery=e.target.value});
        const words=text(l.text,300);words.oninput=()=>l.text=words.value;
        return stack(row(field("Speaker",who),field("Delivery",how)),field("Spoken line",words),
          row(h("label",{},h("input",{type:"checkbox",checked:l.off_screen,onchange:e=>l.off_screen=e.target.checked})," Off screen"),
              btn("Remove line",{quiet:true,onclick:()=>{lines.splice(i,1);draw();}})));
      }));
    }
    draw();
    return stack(note("H3 generates speech and mouth movement together on the next clip render. Use one speaker per shot. Existing takes stay unchanged."),
      editor,row(btn("Add line",{onclick:()=>{lines.push({speaker:lines[0]?.speaker||"",text:"",delivery:""});draw();}}),
      btn("Save dialogue",{main:true,onclick:()=>work("Saving dialogue…",async()=>{
        await api("dialogue",{lines}); await refresh();
      })}),btn("Open shot",{onclick:()=>ctx.goTo({kind:"clip",id:sh.id})})),
      note("For a recorded voiceover, use the Voiceover tab. Avoid adding the same line twice."));
  }
  function composer(sh) {
    const k=prefs.kind, slot=data.times[sh.id];
    if(k==="dialogue") return dialogue(sh);
    const voice=k==="voice", fx=k==="effect";
    const speaker=h("input",{value:sh.lines?.[0]?.speaker||"Narrator",maxlength:60,list:"snd-speakers"});
    const voices=p.settings?.sound_voices||{};
    const list=h("datalist",{id:"snd-speakers"},Object.keys(voices).map(v=>h("option",{value:v})));
    const preset=menu(data.presets[k],voice?voices[speaker.value]:suggestion?.[k]);
    speaker.onchange=()=>{if(voices[speaker.value])preset.value=voices[speaker.value];};
    const words=text(sh.narration?.join(" ")||"");
    const offset=number(fx?suggestion?.offset||0:0,0,slot.seconds,.01);
    const duration=number(fx?Math.min(slot.seconds,1.5):Math.min(slot.seconds,90),.25,90,.01);
    const speed=number(1,.7,1.4,.05), tempo=number(suggestion?.tempo||80,48,160,1);
    const level=number(data.levels[k],-40,12,1),duck=h("input",{type:"checkbox",checked:true});
    const result=stack();
    const make=btn("Generate preview",{main:true,disabled:voice&&!data.installed,onclick:()=>work("Rendering audio locally…",async()=>{
      const {render:c}=await api("render",{kind:k,preset:preset.value,seconds:+duration.value,tempo:+tempo.value,
        speaker:speaker.value,text:words.value,speed:+speed.value,seed:Math.floor(Math.random()*2147483647),
        motif:k==="music" ? suggestion?.motif : undefined});
      if(!here())return;
      const add=btn("Add to cut",{main:true,onclick:()=>work("Adding cue…",async()=>{
        await api("add",{key:c.key,offset:+offset.value,level:+level.value,duck:duck.checked});await refresh();
      })});
      const hint=note("");
      const explain=()=>{hint.textContent="Film time "+time(slot.start+Number(offset.value))+
        (Number(offset.value)+c.seconds>slot.seconds+.01?" · Extends beyond the shot. The film ends at the last cut.":"");};
      explain();offset.oninput=explain;
      result.replaceChildren(h("strong",{},c.label+" · "+c.seconds.toFixed(2)+" s"),player(ctx,c.file),row(field("Offset in shot · s",offset),field("Gain · dB",level)),
        ...(voice?[h("label",{},duck," Lower background under speech")]:[]),hint,add);
    })});
    for(const input of [words,speaker,speed,preset,duration,tempo])input.addEventListener("input",()=>result.replaceChildren());
    return stack(voice?note(data.installed?"Local Kokoro · English speech. The voice choice is saved per speaker when added to Cut.":"Kokoro is unavailable. Check the local speech installation."):
      note(k==="music"?"Locally synthesized instrumental score. Adjust the tempo or extend across shots.":"Locally synthesized sound. Preview each variation before adding it."),
      k==="music" && suggestion?.motif ? note("AI melody · "+suggestion.motif.map(n=>n<0?"–":n+1).join("  ")) : null,
      row(voice?field("Speaker",speaker):null,list,field(voice?"Voice":"Palette",preset),
          voice?field("Speed",speed):field("Duration · s",duration),k==="music"?field("Tempo · BPM",tempo):null),
      voice?field("Voiceover text",words):null,make,result);
  }
  function mixer(){
    const lanes=p.cut?.lanes||[], listen=stack();
    const mix=btn("Preview full mix",{disabled:!data.complete,onclick:()=>work("Mixing the cut…",async()=>{
      const {mix:x}=await api("mix");
      listen.replaceChildren(player(ctx,x.file),note(x.loudness?.lufs!=null?x.loudness.lufs+" LUFS · "+x.loudness.dbtp+" dBTP":"Check for silence."),
        h("a",{cls:"ads-btn",href:ctx.media(x.file),download:"Soundtrack.m4a"},"Save audio"));
    })});
    const change=(l,body)=>work("Saving lane…",async()=>{await post("/ads/api/cut/lane",{name,n:l.n,...body});await refresh();});
    const total=Object.values(data.times).reduce((a,v)=>a+v.seconds,0);
    const laneCards=lanes.map(l=>{
      const level=number(l.level_db,-40,12,1),start=number(l.start_s,0,total,.01);
      return h("details",{cls:"snd-track"},h("summary",{},time(l.start_s)+" · "+l.label+" · "+(l.on?l.level_db+" dB":"Muted")),
        h("div",{cls:"snd-rail"},h("i",{style:{left:100*l.start_s/total+"%",width:Math.min(100,100*(l.seconds||.1)/total)+"%"}})),
        player(ctx,l.file),row(field("Film start · s",start),field("Gain · dB",level),
          btn("Apply",{onclick:()=>change(l,{start_s:+start.value,level_db:+level.value})}),
          btn(l.on?"Mute":"Enable",{quiet:true,onclick:()=>change(l,{on:!l.on})})),
        l.duck?note("Background dips during this voiceover."):null);
    });
    const sh=current(), native=number(sh.level_db||0,-40,12,1);
    return h("section",{cls:"dir-stack snd-card"},h("h2",{cls:"t-section"},"Film mix · "+lanes.length+" lanes"),
      note("Shot sound comes from the kept video. Lanes use film time and stay in place when the cut changes."),
      row(field(sh.id+" native gain · dB",native),btn("Apply",{disabled:!sh.kept,onclick:()=>work("Saving level…",async()=>{
        await post("/ads/api/cut/level",{name,id:sh.id,db:+native.value});await refresh();
      })})),laneCards, !lanes.length?note("No extra lanes yet."):null,
      note(data.complete?"Master target −14 LUFS · −1 dBTP":"Keep a take for each shot to hear the full mix."),
      row(mix,btn("Open Cut",{onclick:()=>ctx.setTab("cut")})),listen);
  }

  function draw(){
    const sh=current(),slot=data.times[sh.id];
    const shot=menu(Object.fromEntries(shots.map(s=>[s.id,s.id+" · "+(s.title||s.action||"Shot").slice(0,55)])),sh.id);
    shot.onchange=()=>{prefs.id=shot.value;suggestion=null;draw();};
    const select=k=>{prefs.kind=k;draw();};
    const tabs=h("div",{cls:"prod-modes"},Object.entries(kinds).map(([k,label])=>h("button",{type:"button",
      "aria-pressed":String(prefs.kind===k),onclick:()=>select(k)},label)));
    const ai=btn("Suggest sound with AI",{onclick:()=>work("Local AI is reading this shot…",async()=>{
      suggestion=(await api("suggest")).plan;
      if(here())draw();
    })});
    const ideas=suggestion?stack(note(suggestion.reason),row(["ambience","effect","music"].map(k=>{
      const v=suggestion[k];
      return v!=="none"?btn(data.presets[k][v]+(k==="effect"?" · "+suggestion.offset+" s":""),{onclick:()=>select(k)}):null;
    }))):null;
    const left=h("section",{cls:"dir-stack snd-card"},row(field("Shot",shot),note(time(slot.start)+" · "+slot.seconds.toFixed(2)+" s")),
      note([sh.sound,sh.music].filter(Boolean).join(" · ") || sh.cuts?.[0]?.action || sh.action || "No sound notes."),
      ai,ideas,tabs,composer(sh));
    root.replaceChildren(h("h2",{cls:"t-section"},"AI Sound Studio"),message,h("div",{cls:"snd-grid"},left,mixer()));
  }
  get("/ads/api/sound/panel?name="+encodeURIComponent(name)).then(r=>{
    if(!here())return;
    if(r.rev!==p.rev){root.replaceChildren(btn("Refresh shot timing",{onclick:refresh}));return;}
    data=r;draw();
  }).catch(e=>{root.replaceChildren(note(e.message));});
  return root;
}
