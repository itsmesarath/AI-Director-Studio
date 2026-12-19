import {h,btn} from "./ui.js";
import {paint} from "./rehearsal.js";
import {drawPerformance} from "./acting.js";

const row=(...kids)=>h("div",{cls:"dir-row"},kids);
const stack=(...kids)=>h("div",{cls:"dir-stack"},kids);
const meta=text=>h("span",{cls:"t-meta"},text);
const option=(value,label)=>h("option",{value},label);
const tc=f=>[Math.floor(f/1440),Math.floor(f/24)%60,f%24].map(v=>String(v).padStart(2,"0")).join(":");
const moves={locked:"Locked",push:"Push in",pull:"Pull back",left:"Pan left",right:"Pan right",up:"Tilt up",down:"Tilt down"};
const clamp=(v,n)=>Math.max(0,Math.min(v,n));

export function rehearsal(ctx,film={},changes={}){
  const body=previzView(ctx,null,{film,changes});
  const modal=ctx.dialog("Intelligent previsualization",body,[meta("Preview only · No shot changes"),
    btn("Close preview",{onclick:()=>modal.remove()})],{stay:true});
}

export function previzView(ctx,switchTab,rough=null){
  const {S,post}=ctx,p=S.data.project,stamp={name:p.name,rev:p.rev,created:p.created};
  const status=h("span",{role:"status",cls:"t-meta"},"Preparing boards…");
  const content=h("fieldset",{cls:"pv-controls dir-stack"});
  const root=h("section",{cls:"dir-stack pv"+(rough?" pv-rehearsal":"")},row(rough?null:h("h3",{},"Previsualization"),status),content);
  const here=()=>root.isConnected&&S.name===p.name;
  let data,index=0,f=0,playing=false,started=0,raf,subject="",mode="focus",sound=true,show=true,grid=false;
  let drafts=true,transition="timeline",exportGuides=false;
  const changes=rough?.changes||{},images=new Map(),audio=new Map();
  const canvas=h("canvas",{"aria-label":"Composition and blocking preview"});
  const stage=h("canvas",{"aria-label":"Estimated blocking stage",hidden:!show});
  const screens=h("div",{cls:"pv-screens"},rough?[canvas,stage]:null);
  const g=canvas.getContext("2d");
  const readout=meta(""),heading=h("strong",{}),sub=h("div",{cls:"pv-sub"});
  const strip=h("div",{cls:"pv-strip"}),inspector=stack(),alerts=stack(),result=stack(),proposal=stack();
  const expression=h("canvas",{cls:"pf-guide",width:480,height:320,"aria-label":"Saved performance"});
  const slider=h("input",{type:"range",min:0,step:1,value:0,"aria-label":"Animatic frame",oninput:()=>{pause();seek(+slider.value);}});
  const play=btn("Play",{main:true,onclick:()=>playing?pause():start()});
  const save=btn("Save boards",{onclick:()=>persist(false)});
  const current=()=>data.rows[index];
  const check=(label,on,fn)=>h("label",{},h("input",{type:"checkbox",checked:on,onchange:e=>fn(e.target.checked)})," "+label);
  const call=(op,extra={})=>post("/ads/api/previz",{...stamp,op,changes,...extra,
    ...(rough?{rehearsal:true,film:rough.film,drafts,transition}:{})});
  function dirty(){
    changes[current().key]=structuredClone(current().spec);
    save.disabled=false;
    status.textContent=Object.keys(changes).length+" unsaved boards";
    result.replaceChildren();
    proposal.replaceChildren();
    draw();
  }
  async function task(message,fn){
    pause();content.disabled=true;status.textContent=message;
    try{await fn();}catch(e){status.textContent=e.message;}
    finally{content.disabled=false;}
  }
  function picture(file){
    if(!file)return null;
    if(!images.has(file)){
      const img=new Image();
      images.set(file,img);
      img.onload=()=>{if(here())draw();};
      img.onerror=()=>{status.textContent="A board image is unavailable. Check Library.";};
      img.src=file.startsWith("data:image/jpeg;base64,")?file:ctx.media(file,1280);
    }
    return images.get(file);
  }
  function draw(){
    const r=current(),s=r.spec,W=canvas.width,H=canvas.height;
    const t=(f-r.start)/Math.max(1,s.frames-1),q=t*t*(3-2*t);
    let k=s.amount/100,x=s.x/100,y=s.y/100;
    if(s.move==="locked")k=0;
    if(s.move==="push")k*=q;
    if(s.move==="pull")k*=1-q;
    if(s.move==="left"||s.move==="right")x=s.move==="left"?1-q:q;
    if(s.move==="up"||s.move==="down")y=s.move==="up"?1-q:q;
    g.fillStyle="#13212c";g.fillRect(0,0,W,H);
    const source=board=>board.plate?"data:image/jpeg;base64,"+board.plate:board.file;
    const img=picture(r.second&&(f-r.start)*100>=s.frames*s.change?r.second:source(r));
    if(rough&&data.rows[index+1])picture(source(data.rows[index+1]));
    if(img?.naturalWidth){
      const base=Math.min(img.naturalWidth/W,img.naturalHeight/H);
      const w=W*base,h=H*base,cw=w/(1+k),ch=h/(1+k);
      g.drawImage(img,(img.naturalWidth-w)/2+(w-cw)*x,(img.naturalHeight-h)/2+(h-ch)*y,cw,ch,0,0,W,H);
    }
    if(rough&&!img){
      g.strokeStyle="#263746";g.lineWidth=1;
      for(let i=1;i<12;i++){
        g.beginPath();g.moveTo(W*(i/12*(1+k)-x*k),0);g.lineTo(W*(i/12*(1+k)-x*k),H);
        g.moveTo(0,H*(i/12*(1+k)-y*k));g.lineTo(W,H*(i/12*(1+k)-y*k));g.stroke();
      }
    }
    if(grid||(!rough&&!r.file)){
      g.strokeStyle="#ffffff55";g.lineWidth=1;
      for(let i=1;i<3;i++){g.beginPath();g.moveTo(W*i/3,0);g.lineTo(W*i/3,H);g.moveTo(0,H*i/3);g.lineTo(W,H*i/3);g.stroke();}
      g.strokeRect(.05*W,.05*H,.9*W,.9*H);
    }
    if(rough){
      const view={x:x*k/(1+k),y:y*k/(1+k),scale:1/(1+k)};
      paint(g,data,r,f-r.start,false,view);
      stage.hidden=!show;
      if(show)paint(stage.getContext("2d"),data,r,f-r.start,true,view);
    }
    else if(show||!r.file){
      const font=Math.max(16,Math.round(Math.min(W,H)/31));
      g.font="600 "+font+"px system-ui";
      for(const [id,[a,b,c,d]] of Object.entries(s.paths)){
        if(s.hidden.includes(id))continue;
        const px=W*(a+(c-a)*t)/100,py=H*(b+(d-b)*t)/100;
        const col=p.library[id].kind==="person"?"#80ebd7":"#ffbf62";
        g.lineWidth=3;g.strokeStyle=col;g.beginPath();g.moveTo(W*a/100,H*b/100);g.lineTo(W*c/100,H*d/100);g.stroke();
        g.fillStyle=col;g.beginPath();g.arc(px,py,10,0,2*Math.PI);g.fill();g.strokeStyle="#091620";g.stroke();
        const text=p.library[id].name,tx=clamp(px+16,W-g.measureText(text).width-4),ty=clamp(py,H-12)+3;
        g.lineWidth=5;g.strokeText(text,tx,Math.max(font,ty));g.fillText(text,tx,Math.max(font,ty));
      }
      if(!playing&&mode==="focus"){
        g.strokeStyle="#fff";g.lineWidth=2;g.strokeRect(s.x*W/100-12,s.y*H/100-12,24,24);
      }
    }
    sub.textContent=data.cues.filter(c=>c.start<=f&&c.end>f).map(c=>(c.speaker?c.speaker+" · ":"")+c.text).join("  /  ");
    slider.value=f;readout.textContent=tc(f)+" / "+tc(data.frames);
    heading.textContent=r.id+"."+String(r.index+1)+" · "+(r.title||r.size);
    if(rough&&r.performance)drawPerformance(expression,r.performance,t*r.performance.seconds);
  }
  canvas.onclick=e=>{
    if(content.disabled)return;
    if(rough){playing?pause():start();return;}
    pause();
    const box=canvas.getBoundingClientRect(),s=current().spec;
    const x=clamp(Math.round((e.clientX-box.left)*100/box.width),100),y=clamp(Math.round((e.clientY-box.top)*100/box.height),100);
    if(mode==="focus"){s.x=x;s.y=y;}
    else if(s.paths[subject]){
      s.paths[subject].splice(mode==="start"?0:2,2,x,y);
      f=mode==="start"?current().start:current().end-1;
    }
    dirty();edit();
  };
  function pause(){
    playing=false;cancelAnimationFrame(raf);
    for(const a of audio.values())a.pause();
    play.firstChild.textContent="Play";
  }
  function sync(){
    if(!sound)return;
    const now=f/24;
    data.lanes.forEach((lane,i)=>{
      const offset=now-lane.start_s;
      let a=audio.get(i);
      if(offset<0||offset>=(lane.seconds||a?.duration||Infinity)){a?.pause();return;}
      if(!a){
        a=new Audio(ctx.media(lane.file));
        a.volume=Math.min(1,Math.pow(10,(lane.level_db||0)/20));
        audio.set(i,a);
      }
      if(a.ended&&offset>=a.duration)return;
      if(a.paused||Math.abs(a.currentTime-offset)>.22)a.currentTime=offset;
      if(a.paused&&!a.error)a.play().catch(e=>{if(playing&&e.name!=="AbortError")status.textContent="Check playback permissions or missing audio.";});
    });
  }
  function tick(){
    if(!here()){pause();return;}
    const next=Math.floor((performance.now()-started)*24/1000);
    if(next>=data.frames){pause();seek(data.frames-1);return;}
    if(f!==next){seek(next);sync();}
    raf=requestAnimationFrame(tick);
  }
  function start(){
    if(f>=data.frames-1)seek(0);
    playing=true;started=performance.now()-f*1000/24;
    play.firstChild.textContent="Pause";sync();tick();
  }
  function seek(frame){
    f=clamp(frame,data.frames-1);
    const i=data.rows.findIndex(r=>r.end>f);
    if(i!==index){
      index=i;mode="focus";edit();proposal.replaceChildren();
      Array.from(strip.children).forEach((el,j)=>el.setAttribute("aria-pressed",String(i===j)));
      const el=strip.children[i];
      if(el){
        const x=el.getBoundingClientRect().left-strip.getBoundingClientRect().left;
        if(x<0||x+el.offsetWidth>strip.clientWidth)strip.scrollLeft+=x;
      }
    }
    draw();
  }
  function rail(){
    strip.replaceChildren(...data.rows.map((r,i)=>h("button",{type:"button","aria-pressed":String(index===i),onclick:()=>{pause();seek(r.start);}},
      r.file||r.plate?h("img",{src:r.plate?"data:image/jpeg;base64,"+r.plate:ctx.media(r.file,240),alt:r.title,loading:"lazy"}):meta("Diagram"),
      row(h("strong",{},rough?r.id+"."+(r.index+1):r.id),meta((r.spec.frames/24).toFixed(1)+" s")))));
    slider.max=data.frames-1;
    alerts.replaceChildren(h("details",{},h("summary",{},"Planning checks · "+data.warnings.length),
      stack(data.warnings.map(meta),meta(data.cues.filter(c=>!c.recorded).length+" text-only cues · Use Sound Studio for recorded voices."))));
  }
  async function refresh(key){
    data=await call("load");
    index=Math.max(0,data.rows.findIndex(r=>r.key===key));
    f=current().start;
    rail();edit();draw();
    if(rough){result.replaceChildren();describe();return;}
    status.textContent=data.rows.length+" boards · "+data.lanes.length+" audio lanes · "+data.cues.length+" cues · "+Object.keys(changes).length+" unsaved";
  }
  function describe(){
    const n=data.rows.filter(r=>r.diagram&&!r.plate).length;
    const plates=data.rows.filter(r=>r.plate).length;
    const proposed=data.rows.filter(r=>r.proposed).length;
    status.textContent=data.rows.length+" cuts · "+(data.rows.length-n-plates)+" boards · "+plates+" layouts · "+n+" diagrams · "+
      (data.frames/24).toFixed(2)+" s"+(proposed?" · Proposed camera moves "+proposed:"");
  }
  function timing(){
    const r=current(),s=r.spec;
    const duration=h("input",{type:"number",min:1/24,max:60,step:"any","aria-label":"Board seconds",value:+(s.frames/24).toFixed(3)});
    duration.onchange=()=>{
      const n=Math.round(+duration.value*24);
      if(!Number.isInteger(n)||n<1||n>1440){duration.value=s.frames/24;return;}
      s.frames=n;dirty();task("Updating cue timing…",()=>refresh(r.key));
    };
    return row(meta("Seconds"),duration,btn("Script length",{quiet:true,onclick:()=>{duration.value=r.duration/24;duration.onchange();}}));
  }
  function edit(){
    const r=current(),s=r.spec,sh=p.shots[r.id],ids=Object.keys(s.paths);
    if(rough){
      const fade=r.fade_in?"Dip to "+r.fade_in.color+" · "+r.fade_in.frames+" frames per side":
        index===0?"Opening":r.index||!sh.join||sh.join==="cut"?"Cut":"Motion carry";
      inspector.replaceChildren(row(h("strong",{},r.id+"."+(r.index+1)+"  /  "+(r.size||"Board")),meta(r.source)),
        h("h3",{},r.title||r.subject||"Untitled shot"),h("div",{},r.action),
        ...(r.performance?[meta("PERFORMANCE  /  "+r.performance.name),expression,meta(r.performance.words)]:[]),
        meta("CAMERA"),h("strong",{},moves[s.move]+(s.move==="locked"?"":" · "+s.amount+"%")+(r.proposed?" · Proposed":"")),
        meta(fade),meta("BLOCKING"),meta(r.board?"Saved or edited board paths":"Estimated from the directed action"),
        ...r.actors.map(a=>row(h("span",{style:{color:a.color}},"●"),a.name,meta(a.tilt?"Tilt":a.walk?"Walking":a.start.join()===a.end.join()?"Hold":"Path"))),
        ...r.states.map(meta),...r.warnings.map(meta));
      inspector.scrollTop=0;
      return;
    }
    if(!ids.includes(subject))subject=ids[0];
    const camera=h("select",{"aria-label":"Camera path",onchange:()=>{pause();s.move=camera.value;dirty();}},Object.entries(moves).map(([v,n])=>option(v,n)));
    camera.value=s.move;
    const percent=meta(s.amount+"%");
    const amount=h("input",{type:"range",min:1,max:40,value:s.amount,"aria-label":"Camera travel",oninput:()=>{s.amount=+amount.value;percent.textContent=s.amount+"%";dirty();}});
    const actor=h("select",{"aria-label":"Blocking subject",onchange:()=>{subject=actor.value;edit();}},ids.map(id=>option(id,p.library[id].name)));
    actor.value=subject||"";
    const aim=h("select",{"aria-label":"Place on board",onchange:()=>{
      pause();mode=aim.value;show=true;
      content.querySelector('[aria-label="Show blocking"]').checked=true;
      seek(mode==="end"?r.end-1:r.start);edit();
    }},option("focus","Camera focus"),ids.length?[option("start","Subject start"),option("end","Subject end")]:null);
    aim.value=mode;
    const art=h("select",{"aria-label":"Board art",onchange:()=>{
      s.art=art.value;dirty();task("Loading board…",()=>refresh(r.key));
    }},option("","Automatic"),Object.entries(data.art).map(([k,v])=>option(k,v.name)));
    art.value=s.art;
    const alternate=h("select",{"aria-label":"Second board",onchange:()=>{
      s.alternate=alternate.value;dirty();task("Loading second board…",()=>refresh(r.key));
    }},option("","Hold first board"),Object.entries(data.art).map(([k,v])=>option(k,v.name)));
    alternate.value=s.alternate;
    const change=h("input",{type:"number",min:1,max:99,value:s.change,"aria-label":"Change at percent",onchange:()=>{
      if(!change.value||!change.checkValidity()){change.value=s.change;return;}
      s.change=+change.value;dirty();seek(Math.min(r.end-1,r.start+Math.ceil(s.frames*s.change/100)));
    }});
    const t=sh.takes.find(t=>t.n===sh.kept),span=S.data.spans?.[r.id];
    const grab=t&&span?h("input",{type:"number",min:1,max:span.out_f-span.in_f,value:1,"aria-label":"Kept frame within trim"}):null;
    const pin=grab?h("details",{},h("summary",{},"Use a frame from take "+t.n),row(grab,btn("Pin frame",{onclick:()=>task("Reading frame…",async()=>{
      if(!grab.value||!grab.checkValidity())throw Error("Choose a frame within the trim.");
      const ret=await call("pin",{id:r.id,take:t.n,frame:span.in_f+(+grab.value)-1});
      s.art=ret.art;dirty();await persist(false);
    })})),meta("Saves pending board edits too. The still approval stays unchanged.")):null;
    const coords=s.paths[subject];
    inspector.replaceChildren(row(h("strong",{},r.size||"Board"),meta(r.source)),art,
      h("details",{open:!!s.alternate},h("summary",{},"Mid-shot change"),alternate,row(meta("Switch at"),change,meta("%"))),
      timing(),row(camera,percent),amount,
      row(aim,ids.length?actor:null),
      ids.length?check("Show "+p.library[subject].name+" marker",!s.hidden.includes(subject),v=>{
        s.hidden=s.hidden.filter(k=>k!==subject);
        if(!v)s.hidden.push(subject);
        dirty();
      }):null,
      meta(mode==="focus"?"Click the board to place focus · "+s.x+"%, "+s.y+"%":coords?"Click the board to place this endpoint · "+coords.join(" / "):""),
      h("details",{},h("summary",{},"Shot direction"),meta(r.action),...r.states.map(meta)),
      ...r.warnings.map(meta),pin,row(btn("Send camera to shot",{quiet:true,disabled:!sh.cuts?.length,onclick:()=>persist(true)}),
        btn("Open shot",{quiet:true,onclick:()=>ctx.goTo({kind:"clip",id:r.id})})),
      meta("Board timing and markers stay in this preview. Sending the camera updates future generation instructions."));
  }
  function persist(apply){
    return task("Saving…",async()=>{
      const key=current().key;
      await call("save",{apply,key});
      S.previzKey=key;
      await ctx.reload();
    });
  }
  function suggest(sequence){
    task("Local AI is planning camera moves…",async()=>{
      const {panels}=await call("suggest",{key:current().key,sequence});
      const key=current().key;
      proposal.replaceChildren(stack(h("strong",{},"Proposed camera paths"),Object.entries(panels).map(([id,v])=>meta(id+" · "+moves[v.spec.move]+" · "+v.spec.amount+"% · "+v.reason)),
        row(btn("Use suggestions",{main:true,onclick:()=>task("Updating boards…",async()=>{
          for(const [id,v] of Object.entries(panels))changes[id]=v.spec;
          proposal.replaceChildren();result.replaceChildren();save.disabled=false;await refresh(key);
        })}),btn("Dismiss",{quiet:true,onclick:()=>proposal.replaceChildren()}))));
      status.textContent="Review before applying.";
    });
  }
  function render(){
    task("Rendering 24 fps animatic and checking the file…",async()=>{
      const r=await call("render",{guides:rough?exportGuides:show});
      result.replaceChildren(row(h("strong",{},"Verified animatic · "+r.seconds.toFixed(2)+" s"),
        h("a",{href:ctx.media(r.file),download:r.file.split("/").pop()},"Download MP4")),
        h("video",{controls:true,preload:"metadata",src:ctx.media(r.file)}));
      status.textContent=r.verification.frames+" frames · saved separately in media/previz";
    });
  }
  function player(){
    const change=()=>task("Refreshing rehearsal…",()=>refresh(current().key));
    const cuts=h("select",{"aria-label":"Preview transitions",onchange:e=>{transition=e.target.value;change();}},
      option("timeline","Timeline transitions"),option("scene","Dip between scenes"));
    const jump=n=>{pause();seek(data.rows[clamp(index+n,data.rows.length-1)].start);};
    content.replaceChildren(row(play,btn("Previous cut",{onclick:()=>jump(-1)}),btn("Next cut",{onclick:()=>jump(1)}),
      cuts,check("Draft stills",drafts,v=>{drafts=v;change();}),
      check("Blocking",show,v=>{show=v;draw();}),check("Audio",sound,v=>{sound=v;if(!v)audio.forEach(a=>a.pause());}),
      check("Export guides",exportGuides,v=>{exportGuides=v;}),
      btn("Export MP4",{title:"Export the picture and audio, optionally overlaying the blocking guides",onclick:render})),result,
      h("div",{cls:"pv-editor"},stack(row(heading,readout),screens,sub,slider),inspector),strip,alerts);
    rail();edit();draw();describe();
  }
  setTimeout(()=>task("Preparing boards…",async()=>{
    data=await call("load");
    if(!data.rows.length){status.textContent="Plan a shot in Story first.";return;}
    index=Math.max(0,data.rows.findIndex(r=>r.key===S.previzKey));
    f=current().start;
    [canvas.width,canvas.height]=data.size;
    if(rough){[stage.width,stage.height]=data.size;stage.onclick=canvas.onclick;player();return;}
    save.disabled=true;
    const toggle=check("Blocking",show,v=>{show=v;draw();});
    toggle.firstChild.setAttribute("aria-label","Show blocking");
    content.replaceChildren(row(btn("AI camera",{onclick:()=>suggest(false)}),btn("Plan up to 8 boards",{onclick:()=>suggest(true)}),
      btn("Intelligent previsualization",{onclick:()=>{pause();rehearsal(ctx,{},changes);}}),
      save,btn("Export animatic",{main:true,onclick:render}),btn("Sound Studio",{quiet:true,onclick:()=>switchTab("Sound Studio")})),
      proposal,h("div",{cls:"pv-editor"},stack(row(heading,readout),canvas,sub,slider,
        row(play,btn("−1",{label:"Previous frame",onclick:()=>{pause();seek(f-1);}}),btn("+1",{label:"Next frame",onclick:()=>{pause();seek(f+1);}}),
          toggle,check("Thirds",grid,v=>{grid=v;draw();}),check("Audio",sound,v=>{sound=v;if(!v)audio.forEach(a=>a.pause());}))),inspector),
      strip,alerts,result,
      data.exports.length?h("details",{},h("summary",{},"Saved animatics · "+data.exports.length),
        stack(data.exports.map(file=>h("a",{href:ctx.media(file),target:"_blank",rel:"noopener"},file.split("/").pop())))):null);
    rail();edit();draw();
    status.textContent=data.rows.length+" boards · "+data.lanes.length+" audio lanes · "+data.cues.length+" cues";
  }),0);
  return root;
}
