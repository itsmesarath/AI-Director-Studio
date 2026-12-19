import {poseEditor} from "./animcode_pose_editor.js";
import {shiftPoseImages} from "./animcode_poses.js";
import {separationEditor} from "./animcode_separation.js";
import {lookDialog,scriptText,unpackScript} from "./animcode_look.js";
import {cinema} from "./animcode_cinema.js";
import {readProgram} from "./animcode_art.js";
import {castEditor} from "./animcode_cast.js";
import {h,btn,icon} from "./ui.js";
import {engine,dimensions} from "./animcode_engine.js";
import {compileLayers,readLayers} from "./animcode_layers.js";
import {layerPanel} from "./animcode_inspector.js";
import {examples} from "./animcode_scenes.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const button=(text,action,opts={})=>btn(text,{...opts,onclick:action});
const option=(value,label)=>h("option",{value},label);
const choose=(label,items)=>h("select",{"aria-label":label,title:label},items.map(a=>Array.isArray(a)?option(...a):option(a,a)));
const time=(f,fps)=>[Math.floor(f/fps/60),Math.floor(f/fps)%60,f%fps].map(x=>String(x).padStart(2,"0")).join(":");
const preset=(index=0)=>({...examples[index],fps:24,frames:144,aspect:"16:9",size:1080,images:[]});
const copy=x=>JSON.parse(JSON.stringify(x));
function highlight(value,layer){
  const parts=document.createDocumentFragment();
  const pattern=/\/\/[^\n]*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b(?:const|let|var|if|else|for|of|return|function|new|break|continue|while|true|false)\b|\b(?:ctx|W|H|t|u|fps|frames|frame|images|TAU|Math)\b|\b\w+(?=\()|(?:\d+\.?\d*|\.\d+)/g;
  let end=0;
  if(value.length>40000){layer.textContent=value;return;}
  for(const match of value.matchAll(pattern)){
    const token=match[0];
    const color=token.startsWith("//")?"#8b9fad":/^["']/.test(token)?"#bbdba6":/^[.0-9]/.test(token)?"#ffbb86":
      value[match.index+token.length]==="("?"#93d5ef":/^(?:ctx|W|H|t|u|fps|frame|frames|images|TAU|Math)$/.test(token)?"#ffd99c":"#d6a5ff";
    parts.append(value.slice(end,match.index),h("span",{style:{color}},token));
    end=match.index+token.length;
  }
  parts.append(value.slice(end)+"\n");
  layer.replaceChildren(parts);
}
const refs=p=>[
  ...Object.values(p.library).map(i=>({label:i.name,file:i.versions.find(v=>v.n===i.approved)?.file})),
  ...Object.values(p.shots).map(sh=>({label:sh.id+" · "+sh.title,file:sh.still.versions.find(v=>v.n===sh.still.approved)?.file}))
].filter(a=>a.file&&/\.(png|jpe?g|webp)$/i.test(a.file));

export function animCodeView(ctx){
  const {S,post,media}=ctx, project=()=>S.data.project;
  const stamp={name:S.name,created:project().created};
  const api=(op,fields={})=>post("/ads/api/animcode",{...stamp,op,...fields});
  const docs=()=>Object.values(project().animcode?.scenes||{});
  const movies=()=>project().animcode?.exports||[];
  const key="ads.animcode.v1:"+stamp.name+":"+stamp.created;
  let doc=preset(),draft=false,changed=false,closed=false,running=false,playing=false,player=null;
  let frame=0,last=-1,epoch=0,raf=0,base=0,start=0,exporter,session,cancelled=false;
  try{
    const cached=JSON.parse(localStorage.getItem(key));
    if(cached?.doc){
      doc=cached.doc;changed=cached.changed;
      const saved=docs().find(x=>x.id===doc.id);
      if(!changed&&saved)doc=copy(saved);
      draft=true;
    }else if(docs().length){doc=copy(docs().at(-1));draft=true;}
  }catch{}
  const root=box("ac-work");
  const alive=()=>!closed&&stamp.name===S.name&&S.data?.project?.created===stamp.created;
  const name=h("input",{"aria-label":"Composition name",maxlength:96});
  const note=h("span",{cls:"ac-note",role:"status"}),error=h("div",{cls:"ac-error",role:"alert",hidden:true});
  const status=(msg,bad=false)=>{note.textContent=msg;error.hidden=!bad;error.textContent=bad?msg:"";};
  const fail=e=>{if(alive())status(e.message||String(e),true);};
  function cache(){
    try{localStorage.setItem(key,JSON.stringify({doc,changed}));}catch{status("Local draft unavailable. Save this scene to keep it.",true);}
  }
  const canvas=h("canvas",{"aria-label":"AnimCode preview",width:960,height:540});
  const screen=box("ac-screen",canvas);
  const sceneName=h("span",{cls:"ac-scene-name"});
  const progress=h("progress",{max:1,value:0,"aria-label":"Export progress"});
  const exportLabel=h("span",{}),cancel=button("Cancel",()=>{cancelled=true;exporter?.stop();});
  const progressRow=box("ac-progress",progress,exportLabel,cancel);
  progressRow.hidden=true;
  const seek=h("input",{type:"range",min:0,max:143,value:0,step:1,"aria-label":"Timeline"});
  const counter=h("span",{cls:"ac-counter"});
  const play=button("Play",toggle,{icon:"play",title:"Play or pause"});
  const sound=h("span",{cls:"ac-meta"},"Silent MP4");
  const aspect=choose("Aspect ratio",["16:9","9:16","1:1"]);
  const size=choose("Resolution",[[1080,"1080p"],[720,"720p"]]);
  const fps=choose("Frame rate",[24,25,30,60].map(f=>[f,f+" fps"]));
  const duration=h("input",{type:"number",min:0.02,max:180,step:"any","aria-label":"Duration in seconds",title:"Duration in seconds"});
  const source=h("textarea",{"aria-label":"Scene code",spellcheck:"false",wrap:"off",autocapitalize:"off",autocomplete:"off"});
  const ink=h("pre",{cls:"ac-ink","aria-hidden":"true"});
  const lines=h("pre",{cls:"ac-lines","aria-hidden":"true"});
  const count=h("span",{cls:"ac-meta"});
  function numbering(){
    const n=source.value.split("\n").length;
    lines.textContent=Array.from({length:n},(_,i)=>i+1).join("\n");
    highlight(source.value,ink);syncText();
    count.textContent=n+" lines";
  }
  function syncText(){
    lines.scrollTop=source.scrollTop;
    ink.style.width=source.clientWidth+"px";ink.style.height=source.clientHeight+"px";
    ink.scrollTop=source.scrollTop;ink.scrollLeft=source.scrollLeft;
  }
  const resize=new ResizeObserver(syncText);resize.observe(source);
  source.onscroll=syncText;
  source.oninput=()=>{doc.code=source.value;numbering();dirty();};
  source.onkeydown=e=>{
    if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();run();}
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="s"){e.preventDefault();save();}
    if(e.key==="Tab"&&!e.shiftKey){e.preventDefault();source.setRangeText("  ",source.selectionStart,source.selectionEnd,"end");source.oninput();}
  };
  name.oninput=()=>{doc.title=name.value;dirty(false);};
  for(const el of [fps,size,aspect,duration])el.onchange=()=>{
    const seconds=Math.min(180,Math.max(1/Number(fps.value),Number(duration.value)||1));
    doc.fps=Number(fps.value);doc.aspect=aspect.value;doc.size=Number(size.value);
    doc.frames=Math.round(seconds*doc.fps);frame=Math.min(frame,doc.frames-1);
    dirty();settings();
    if(examples.some(x=>x.code===doc.code)||readLayers(doc.code))run(false);
  };
  const chooser=choose("Start a composition",[]);
  const tray=box("ac-images"),imports=h("input",{type:"file",accept:"image/png,image/jpeg,image/webp,image/svg+xml",multiple:true,hidden:true});
  const lock=(on)=>{
    running=on;
    root.querySelectorAll("input,textarea,select,button").forEach(el=>{if(el!==cancel&&el!==prompt&&el!==directBtn)el.disabled=on;});
    root.classList.toggle("ac-busy",on);
  };
  function dirty(stale=true){
    fix.hidden=true;
    if(stale)stop();
    changed=true;cache();status(stale?"Edited · Run to preview":"Unsaved changes");
  }
  function settings(){
    name.value=doc.title;source.value=doc.code;numbering();
    lookButton.setAttribute("aria-pressed",String(!!doc.cinematic));
    aspect.value=doc.aspect;size.value=doc.size;fps.value=doc.fps;
    duration.value=Number((doc.frames/doc.fps).toFixed(3));
    seek.max=doc.frames-1;clock();
    const [w,height]=dimensions(doc);
    sceneName.textContent=w+" × "+height+"   /   "+doc.frames+" frames";
    canvas.style.aspectRatio=w+" / "+height;
    chooser.replaceChildren(option("","New / open"),h("optgroup",{label:"Starter scenes"},examples.map((x,i)=>option("p"+i,x.title))),
      docs().length?h("optgroup",{label:"Saved scenes"},docs().map(x=>option("d"+x.id,x.title))):nullOption());
    images();tab(!!readLayers(doc.code));
  }
  function nullOption(){return h("optgroup",{hidden:true,label:"Saved scenes"});}
  function open(next,auto=false){
    stop();doc=copy(next);changed=false;frame=0;last=-1;settings();cache();
    canvas.width=960;canvas.height=540;
    if(auto)run(false);else status("Review the code and press Run");
  }
  function replace(next,auto=false){
    const switchTo=()=>{undo=null;back.hidden=true;open(next,auto);};
    if(!changed){switchTo();return;}
    const ask=ctx.dialog("Unsaved changes",h("p",{},"Save the current scene before opening another?"),[
      button("Cancel",()=>ask.remove()),button("Discard changes",()=>{ask.remove();switchTo();}),
      button("Save and open",async()=>{ask.remove();if(await save())switchTo();},{main:true})]);
  }
  chooser.onchange=()=>{
    const id=chooser.value;chooser.value="";
    if(id.startsWith("p"))replace(preset(Number(id.slice(1))),true);
    if(id.startsWith("d"))replace(docs().find(x=>x.id===id.slice(1)));
  };
  function clock(){
    seek.value=frame;
    counter.textContent=time(frame,doc.fps)+" / "+time(doc.frames,doc.fps);
    seek.style.setProperty("--pos",100*frame/Math.max(1,doc.frames-1)+"%");
  }
  function pause(){playing=false;cancelAnimationFrame(raf);play.querySelector("span").textContent="Play";}
  function stop(){pause();epoch++;player?.stop();player=null;last=-1;}
  function display(bitmap){
    if(canvas.width!==bitmap.width||canvas.height!==bitmap.height){canvas.width=bitmap.width;canvas.height=bitmap.height;}
    canvas.getContext("2d").drawImage(bitmap,0,0);bitmap.close();
  }
  let drawing=false;
  async function paint(){
    if(!player||drawing||running)return;
    const job=epoch;drawing=true;
    try{
      while(last!==frame&&job===epoch){
        const f=frame,bmp=await player.render(f);
        if(job!==epoch){bmp.close();return;}
        display(bmp);last=f;
      }
    }catch(e){if(job===epoch){stop();diagnose(e);}}
    finally{drawing=false;if(epoch!==job&&player)paint();}
  }
  function tick(now){
    if(!playing)return;
    frame=(base+Math.floor((now-start)*doc.fps/1000))%doc.frames;
    clock();paint();raf=requestAnimationFrame(tick);
  }
  function toggle(){
    if(playing){pause();return;}
    if(!player){run(true);return;}
    base=frame;start=performance.now();playing=true;
    play.querySelector("span").textContent="Pause";raf=requestAnimationFrame(tick);
  }
  function run(animate=true){
    if(running||!alive())return;
    stop();fix.hidden=true;player=engine(root,copy(doc),media);
    status("Preview · "+(changed?"unsaved":"ready"));paint();
    if(animate)toggle();
  }
  function scrub(f){
    pause();frame=Math.max(0,Math.min(doc.frames-1,f));clock();
    if(player)paint();else status("Press Run to preview this frame");
  }
  seek.oninput=()=>scrub(Number(seek.value));
  canvas.onclick=()=>{if(!running)toggle();};
  function changeImage(i,j){
    if(j!==null&&(j<0||j>=doc.images.length))return;
    const rows=readLayers(doc.code);
    if(rows){
      const linked=rows.filter(l=>l.kind==="image"||l.kind==="art");
      if(j===null&&(linked.some(l=>Number(l.content)===i)||(doc.images.length===1&&rows.some(l=>l.kind==="montage")))){
        issue("Change the layer’s image index or remove the linked layer first.");return;
      }
      if(!shiftPoseImages(rows,i,j)){issue("Delete the pose using this image before removing it.");return;}
      for(const row of linked){
        const n=Number(row.content);
        if(j===null&&n>i)row.content=String(n-1);
        else if(j!==null&&(n===i||n===j))row.content=String(n===i?j:i);
      }
      doc.code=source.value=compileLayers(rows);numbering();tab(true);
    }
    if(j===null)doc.images.splice(i,1);
    else [doc.images[j],doc.images[i]]=[doc.images[i],doc.images[j]];
    refreshImages();
  }
  function images(){
    tray.replaceChildren(...doc.images.map((a,i)=>{
      const move=j=>changeImage(i,j);
      return box("ac-slot",h("img",{src:media(a.file,192),alt:a.label,title:a.label}),
        h("span",{},"["+i+"]"),box("ac-tools",button("‹",()=>move(i-1),{title:"Move left"}),button("›",()=>move(i+1),{title:"Move right"}),
        button("×",()=>changeImage(i,null),{title:"Remove from scene"})));
    }));
    if(!doc.images.length)tray.append(h("span",{cls:"ac-meta"},"Drop images here or choose approved artwork."));
  }
  function refreshImages(){images();dirty();if(readLayers(doc.code)||examples.some(x=>x.code===doc.code))run(false);}
  function library(){
    const all=refs(project());
    const grid=box("ac-library");
    const modal=ctx.dialog("Approved artwork",all.length?grid:h("p",{},"Approve a Library image or a shot still first."),[button("Close",()=>modal.remove())]);
    for(const a of all)grid.append(h("button",{type:"button",title:a.label,onclick:()=>{
      if(doc.images.length>=12){ctx.toast("Use up to 12 images.");return;}
      doc.images.push(a);refreshImages();modal.remove();
    }},h("img",{src:media(a.file,192),loading:"lazy",alt:""}),h("span",{},a.label)));
  }
  async function upload(files){
    if(running||!files.length)return;
    if(doc.images.length+files.length>12){status("Use up to 12 images.",true);return;}
    pause();lock(true);status("Importing images…");
    try{
      for(const file of files){
        if(!alive())return;
        if(!/^image\/(png|jpeg|webp|svg\+xml)$/.test(file.type)||file.size>32*1024*1024)throw Error("Choose PNG, JPEG, WebP or SVG up to 32 MB.");
        const url=URL.createObjectURL(file);
        try{
          const img=new Image();img.src=url;await img.decode();
          const scale=Math.min(1,2880/Math.max(img.naturalWidth,img.naturalHeight));
          const tmp=h("canvas",{width:Math.max(1,Math.round(img.naturalWidth*scale)),height:Math.max(1,Math.round(img.naturalHeight*scale))});
          tmp.getContext("2d").drawImage(img,0,0,tmp.width,tmp.height);
          const result=await api("image",{image:tmp.toDataURL("image/png").split(",")[1]});
          doc.images.push({file:result.file,label:file.name});changed=true;cache();
        }finally{URL.revokeObjectURL(url);}
      }
      lock(false);refreshImages();
    }catch(e){images();dirty();fail(e);}
    finally{imports.value="";lock(false);}
  }
  imports.onchange=()=>upload([...imports.files]);
  root.ondragover=e=>{e.preventDefault();root.classList.add("ac-drop");};
  root.ondragleave=()=>root.classList.remove("ac-drop");
  root.ondrop=e=>{e.preventDefault();root.classList.remove("ac-drop");upload([...e.dataTransfer.files]);};
  async function persist(asCopy=false){
    const saved=await api("save",{doc,sceneId:asCopy?null:doc.id,version:asCopy?0:doc.version||0});
    doc=saved.scene;changed=false;cache();
    if(alive()){await ctx.reload();if(alive()){settings();status("Saved to project");}}
    return true;
  }
  async function save(asCopy=false){
    if(running)return false;
    lock(true);
    try{return await persist(asCopy);}catch(e){fail(e);return false;}finally{lock(false);}
  }
  function history(selected,action){
    pause();
    const results=[...movies()].reverse();
    if(!results.length){ctx.toast("Export a scene first.");return;}
    const choice=choose("Rendered clips",results.map((v,i)=>[i,v.title+" · "+v.width+" × "+v.height+" · "+v.seconds+"s"]));
    choice.value=Math.max(0,results.findIndex(v=>v.id===selected));
    const film=h("video",{controls:true,playsinline:true,style:{width:"100%",maxHeight:"48vh",background:"#080b14",borderRadius:"8px"}});
    const link=h("a",{cls:"ads-btn is-main"},"Download MP4");
    const help=h("p",{cls:"t-meta"});
    const add=button("Add to Cut",async()=>{
      add.disabled=true;
      try{
        const result=await api("append",{videoId:results[choice.value].id,rev:project().rev});
        modal.remove();if(!alive())return;
        await ctx.reload();ctx.toast(result.shot+" added to the end of the film.");
        ctx.setTab("cut");
      }catch(e){help.textContent=e.message;add.disabled=false;}
    });
    const update=()=>{
      const v=results[choice.value];
      link.href=film.src=media(v.file);link.download=v.title.replace(/[^\w -]/g,"_")+".mp4";
      add.disabled=v.source.aspect!==project().aspect||v.source.fps!==project().fps;
      help.textContent=add.disabled?"To add this to Cut, export at "+project().aspect+" and "+project().fps+" fps.":"Add to Cut appends one new shot to the end of your film.";
    };
    choice.onchange=update;update();
    const modal=ctx.dialog("AnimCode exports",box("ac-results",choice,film,help),[
      button("Close",()=>modal.remove()),button("Open source",()=>{modal.remove();replace(results[choice.value].source);}),add,link]);
    if(action==="download")link.click();
    if(action==="append")add.focus();
  }
  async function exportVideo(){
    if(running)return;
    stop();lock(true);cancelled=false;progress.value=0;progressRow.hidden=false;exportLabel.textContent="Preparing";
    status("Rendering locally…");
    try{
      if(changed||!doc.id)await persist();
      if(!alive()||cancelled)return;
      const task=await api("begin",{sceneId:doc.id,version:doc.version});
      session=task.token;
      if(!alive()||cancelled)return;
      exporter=engine(root,copy(doc),media,true);
      const tmp=h("canvas",{width:exporter.width,height:exporter.height}),gc=tmp.getContext("2d",{alpha:false});
      for(let i=0;i<doc.frames;){
        const batch=[],first=i;let length=0;
        while(i<doc.frames&&batch.length<5&&length<3000000){
          if(!alive()||cancelled)throw Error("Export cancelled.");
          const bmp=await exporter.render(i);
          gc.drawImage(bmp,0,0);display(bmp);
          const data=tmp.toDataURL("image/png").split(",")[1];
          length+=data.length;batch.push(data);i++;
        }
        const res=await api("batch",{token:session,start:first,batch});
        if(res.received!==i)throw Error("Unexpected frame count.");
        frame=i-1;clock();progress.value=i/doc.frames;exportLabel.textContent=i+" / "+doc.frames;
      }
      if(cancelled||!alive())return;
      exportLabel.textContent="Verifying";cancel.disabled=true;
      const {video}=await api("finish",{token:session});
      session=null;
      if(alive()){
        await ctx.reload();
        if(alive()){status("Export complete");history(video.id);}
      }
    }catch(e){if(alive()){if(cancelled)status("Export cancelled");else fail(e);}}
    finally{
      exporter?.stop();exporter=null;
      if(session)await api("cancel",{token:session}).catch(()=>{});
      session=null;progressRow.hidden=true;lock(false);cancel.disabled=false;
      frame=doc.frames-1;clock();
    }
  }
  function guide(){
    const body=box("ac-guide",
      h("p",{},"AI Director turns a brief into layers. Try “Use S01 for 7 seconds with rain and a butterfly”. Review the plan before you apply it. In Studio chat, start with AnimCode."),
      h("p",{},"Pure code writes a complete JavaScript scene without images. Try “Pure code, a clockwork sky with orbiting planets, 8 seconds”. Review the script, run the preview, then Check frames to see the sequence. Ask “Revise the film…” to change the program."),
      h("p",{},"Cinematic adds WebGL lighting, water and 3D geometry. Try “Cinematic moonlight, sapphire, ripples 40” or “Direct cinematography for warm afternoon rain”. Use “Auto balance cinematic” to check the exposure. Camera keys control framing and focus. Try “Direct camera to push in on Daughter’s hand then return to both faces” or “Set camera key at 50% x 35 y 58 zoom 150 blur 42 focus hand Daughter”."),
      h("p",{},"AI Inbetweening creates editable drawings ahead of existing pose cuts. Try “Inbetween all poses with 2 drawings every 1 frame smooth” or “Inbetween Notice to Glance with 3 drawings linear for Daughter”."),
      h("p",{},"Generate one image for a separated cast with “Generate pose Glance at 30% over 3% heads only — The girl looks up and her father smiles”. Or try “Capture pose Turn from image 1”, “Set Father pose Turn at 35% over 5%”, “Set Father pose Original at 80%”, or “Open poses”."),
      h("p",{},"Mark the actors in Characters. Use “Separate characters”, “Bring Daughter to front”, “Split Daughter arm” or “Mask Daughter include 36 83” to refine the cutouts. Use Skeleton for landmarks and Joints for rotations. After separation try “Enable character mesh”, “Open mesh”, “Set Daughter mesh shape to 80”, “Set Father mesh fabric to 45”, “Set all mesh detail to 2”, “Set Father mesh blend to 50” or “Disable mesh for Daughter”. Try “Open joints”, “Set Daughter forearm A to 6 at 40%”, “Set Father hand B to -4 at 50%”, or “Clear joint motion for Father”. Try “Set Daughter lean to 2 at 70%”, “Auto walk Father strength 48 pace 52” or “Direct skeletal animation — Father leans in”. “Enable living characters” adds natural motion. Try “Set Daughter follow to 90 at 40%”, “Set Father partner to 85”, or “Direct living characters — Father raises his brows while Daughter smiles”. Try “Direct performance — Daughter smiles as Father nods” or “Set Father tilt to 3 at 50%”. Add elbow, wrist and fingertip pins for gestures. Try “Attach butterfly to Daughter fingertip from 40% to 65%”."),
      h("p",{},"Use a layer name or kind for exact edits. Try “Hide rain”, “Set butterfly opacity to 50% at 75%” or “Raise butterfly”. Other commands include “Set 24 fps”, “Go to frame 48”, “Save copy” and “Export MP4”."),
      h("p",{},"Write JavaScript for a single Canvas 2D frame. Run with Ctrl + Enter, save with Ctrl + S. Use time or frame values for repeatable motion."),
      ...[["ctx · W · H","Canvas context and output width and height in pixels."],
        ["t · u · frame · frames · fps","Seconds, normalized progress (0–1), frame index, total frames and rate."],
        ["images[0]","First image in the tray. Use ctx.drawImage for independent layers."],
        ["cover(i, zoom, x, y, alpha)","Fill the canvas with image i. Zoom starts at 1. Position and opacity use 0–1."],
        ["mix(a,b,u) · ease(u) · key(t,0,2,10,90)","Interpolate, smooth a value, or ease from 10 to 90 over two seconds."],
        ["circle(x,y,r,color) · TAU · rand(i)","Draw a circle, use a full turn or get a repeatable random value per index. Use new Path2D(path) for SVG paths."]].map(([a,b])=>box("ac-help",h("code",{},a),h("p",{},b))),
      h("p",{},"Use trusted code only. Drawing runs in a separate worker without Studio controls or network access. Imported SVGs become still images. Add sound in Cut."));
    const modal=ctx.dialog("AnimCode reference",body,[button("Done",()=>modal.remove(),{main:true})]);
  }
  const sourceInput=h("input",{type:"file",accept:".js,.txt",hidden:true});
  sourceInput.onchange=async()=>{
    const file=sourceInput.files[0];sourceInput.value="";
    if(!file)return;
    try{
      if(file.size>240000)throw Error("Choose a script up to 240 KB.");
      const code=(await file.text()).replace(/\r\n/g,"\n").trimEnd();
      if(alive()&&!running)replace({...doc,title:file.name.slice(0,90),id:undefined,version:0,...unpackScript(code)});
    }catch(e){fail(e);}
  };
  function downloadCode(){
    const url=URL.createObjectURL(new Blob([scriptText(doc)],{type:"text/plain"}));
    const a=h("a",{href:url,download:doc.title.replace(/[^\w -]/g,"_")+".js"});
    a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
  const codeBox=box("ac-code",lines,box("ac-edit",ink,source)), panel=box("ac-layer-panel");
  const codeTab=button("Code",()=>tab(false),{quiet:true}),layerTab=button("Layers",()=>tab(true),{quiet:true});
  const prompt=h("input",{"aria-label":"Direct AnimCode",maxlength:1850,placeholder:"Describe a scene or refine a layer. Try “S01, warm light and drifting petals, 6 seconds”"});
  const directBtn=button("Direct",()=>requestPlan(prompt.value),{icon:"stage",main:true});
  const receipt=h("span",{cls:"ac-resume"});
  const back=button("Undo AI",()=>{
    if(!undo||running)return;
    const prev=undo;undo=null;back.hidden=true;open(prev,false);dirty();tab(!!readLayers(doc.code));
    receipt.textContent="Restored previous scene";status("Review and run");
  });
  let undo=null,waiting=false;
  back.hidden=true;
  const fix=button("Fix with AI",()=>requestPlan("Fix this AnimCode script error"),{quiet:true});
  fix.hidden=true;
  let cutStamp;
  const separation=separationEditor(ctx,{api,issue,apply:rows=>{
    if(!alive()||running||cutStamp!==JSON.stringify(doc)){issue("The composition changed. Open separation again.");return false;}
    const code=compileLayers(rows);
    if(new TextEncoder().encode(code).length>240000){issue("Simplify this composition before separating more actors.");return false;}
    undo=copy(doc);back.hidden=false;
    const title=doc.title.replace(/ · Separated$/,"").slice(0,81)+" · Separated";
    open({...doc,title,code,id:undefined,version:0},false);dirty();tab(true);run(true);
    return true;
  }});
  function poses(command={}){
    if(running)return;
    const rows=readLayers(doc.code);
    if(!rows){issue("Open a layered character scene first.");return;}
    const before=JSON.stringify(doc);
    pause();
    const photos=copy(doc.images);
    const fits=result=>new TextEncoder().encode(scriptText({...doc,code:compileLayers(result)})).length<=240000;
    poseEditor(ctx,{api,issue,fits,frames:doc.frames,style:doc.cinematic?.look,apply:result=>{
      if(!alive()||running||before!==JSON.stringify(doc)){issue("The composition changed. Open Poses again.");return false;}
      const code=compileLayers(result);
      if(!fits(result)){issue("Remove an unused pose to keep this scene portable.");return false;}
      undo=copy(doc);back.hidden=false;
      const title=doc.title.replace(/ · Poses$/,"").slice(0,70)+" · Poses";
      open({...doc,title,images:photos,code,id:undefined,version:0},false);dirty();tab(true);run(true);
      return true;
    }},rows,photos,100*frame/Math.max(1,doc.frames-1),command);
  }
  function separate(command){
    if(running)return;
    const rows=readLayers(doc.code);
    if(!rows){issue("Open a layered character scene first.");return;}
    pause();cutStamp=JSON.stringify(doc);separation.show(rows,doc.images,command);
  }
  function characters(which=0,skeleton=false){
    if(running)return;
    const rows=readLayers(doc.code);
    if(!doc.images.length){issue("Add an image, then choose Characters.");library();return;}
    const layers=rows||[],art=layers.filter(r=>r.kind==="art")[which]||{kind:"art",name:"Character art",
      content:"0",color:"#14203c",keys:[[0,50,50,100,0,100]],visible:true,amount:50};
    if(!layers.includes(art)){
      if(layers.length>=16){issue("Make room for an art layer first.");return;}
      layers.unshift(art);
    }
    const image=doc.images[Number(art.content)];
    if(!image){issue("Choose a valid art image index.");return;}
    pause();
    castEditor(ctx,layers,art,media(image.file),100*frame/Math.max(1,doc.frames-1),result=>{
      if(!alive()||running)return;
      undo=copy(doc);back.hidden=false;
      if(!rows){doc.id=undefined;doc.version=0;doc.title="Character animation";}
      doc.code=source.value=compileLayers(result);dirty();settings();run(true);
    },skeleton,(doc.frames-1)/doc.fps);
  }
  function changeLook(settings){
    if(!alive()||running)return;
    undo=copy(doc);back.hidden=false;
    const next={...doc,cinematic:settings};
    if(settings){
      next.title=(doc.title.replace(/ · Cinematic$/,"").slice(0,81)+" · Cinematic").trim();
      delete next.id;next.version=0;
    }
    open(next,false);dirty();
    if(settings||examples.some(x=>x.code===doc.code)||readLayers(doc.code))run(true);
  }
  const lens=lookDialog(ctx,{root,pause,doc:()=>copy(doc),ready:()=>!!player,
    apply:changeLook,disable:()=>changeLook(undefined)});
  const lookButton=button("Cinematic",()=>lens.show(),{quiet:true,title:"Camera, lighting, 3D geometry and water"});
  const pure=cinema(ctx,{
    root,pause,doc:()=>copy(doc),brief:()=>prompt.value,playable:()=>!!player,fail:msg=>issue(msg),
    seek:f=>{scrub(f);if(!player)run(false);},ask:msg=>requestPlan(msg),
    apply:(next,playNow)=>{
      if(!alive()||running)return;
      undo=copy(doc);back.hidden=false;
      if(doc.cinematic&&next.inherit)next.cinematic=copy(doc.cinematic);
      delete next.inherit;open(next,false);dirty();tab(false);prompt.value="";
      if(playNow)run(true);
    },
    vision:async data=>{
      const rev=project().rev;
      const {proposal}=await post("/ads/api/director/conversation",{...stamp,rev,
        message:"AnimCode inspect frames",animcode:data,history:[]});
      if(!alive()||project().rev!==rev||proposal.op!=="critique")throw Error("Check frames again in the current project.");
      return proposal;
    }
  });
  const director=box("ac-direct",h("strong",{},"AI Director"),prompt,directBtn,button("Pure code",pure.open,{icon:"code"}),button("Characters",()=>characters(),{quiet:true,title:"Living Characters · gaze, expression, hands and wind"}),fix,back);
  const diagnose=(message)=>{fail(message);fix.hidden=false;};
  function tab(use){
    panel.hidden=!use;codeBox.hidden=use;
    codeTab.setAttribute("aria-pressed",String(!use));layerTab.setAttribute("aria-pressed",String(use));
    if(!use){requestAnimationFrame(syncText);return;}
    layerPanel(panel,readLayers(doc.code),{
      characters,images:()=>doc.images.length,seconds:()=>doc.frames/doc.fps,time:()=>100*frame/Math.max(1,doc.frames-1),
      seek:x=>scrub(Math.round(x*(doc.frames-1)/100)),
      warn:msg=>ctx.toast(msg),
      change:layers=>{
        doc.code=source.value=compileLayers(layers);numbering();dirty();run(false);
      },
      create:()=>replace({...doc,title:"New layers",id:undefined,version:0,code:compileLayers([{
        kind:doc.images.length?"art":"solid",name:"Background",content:"0",color:"#14203c",keys:[[0,50,50,100,0,100]],visible:true,amount:50}])},true)
    });
  }
  function context(){
    return {title:doc.title,images:doc.images,cinematic:doc.cinematic,layers:readLayers(doc.code),fps:doc.fps,aspect:doc.aspect,
      seconds:doc.frames/doc.fps,size:doc.size,...(readProgram(doc.code)||{}),...(!fix.hidden?{code:doc.code,error:error.textContent}:{})};
  }
  function issue(msg){ctx.toast(msg,"bad");}
  async function requestPlan(message){
    if(waiting||!message.trim())return;
    if(running&&!/cancel|stop/i.test(message))return;
    const requested=JSON.stringify(doc),rev=project().rev;
    pause();waiting=true;directBtn.disabled=true;directBtn.querySelector("span").textContent="Directing…";
    try{
      const {proposal}=await post("/ads/api/director/conversation",{...stamp,rev,
        message:"AnimCode "+message.trim().replace(/^anim\s*code\b[,: ]*/i,""),animcode:context(),history:[]});
      if(!alive())return;
      if(rev!==project().rev||requested!==JSON.stringify(doc))throw Error("The scene changed. Send that direction again.");
      accept(proposal);
    }catch(e){issue(e.message);}
    finally{waiting=false;directBtn.disabled=false;directBtn.querySelector("span").textContent="Direct";}
  }
  prompt.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing){e.preventDefault();requestPlan(prompt.value);}};
  function stagePlan(r){
    const correcting=r.op==="repair",plan=copy(r.plan||{}),stampBefore=JSON.stringify(doc);
    let corrected=false;
    if(!correcting&&!r.precise){
      // Some local models label full-length background motion in seconds instead of percent.
      const rows=plan.layers,seconds=plan.seconds;
      if(seconds<20&&rows.some(l=>l.keys.at(-1)[0]>seconds)&&
         rows.filter(l=>l.keys.length>1&&l.keys.at(-1)[0]===seconds).length>=2){
        for(const row of rows){
          if(["art","rain","dust","light","petals"].includes(row.kind)&&row.keys.length>1&&row.keys.at(-1)[0]===seconds){
            row.keys.forEach(k=>{k[0]=Number((k[0]*100/seconds).toFixed(3));});corrected=true;
          }
        }
      }
    }
    const proposed=correcting?{...doc,code:r.code}:{title:plan.title,code:compileLayers(plan.layers),images:plan.images,
      fps:plan.fps,frames:plan.frames,size:plan.size,aspect:plan.aspect,cinematic:doc.cinematic};
    function apply(render){
      if(plan.layers?.some(l=>l.actors?.some(a=>a.poses?.length))&&new TextEncoder().encode(scriptText(proposed)).length>240000){issue("Remove an unused pose to keep this scene portable.");return;}
      if(!alive()||JSON.stringify(doc)!==stampBefore||running){issue("The composition changed. Ask again.");return;}
      modal.remove();
      undo=copy(doc);back.hidden=false;
      open(proposed,false);dirty();tab(!correcting);fix.hidden=true;
      receipt.textContent=(r.model||"Director")+" · "+(correcting?"Correction":"Scene ready");
      if(render)exportVideo();else run(true);
    }
    const body=box("ac-proposal",h("p",{},r.reply),
      correcting?h("pre",{},r.code):box("ac-plan-list",plan.layers.map(l=>box("ac-row",
        h("i",{style:{backgroundColor:l.color}}),h("strong",{},l.name),h("small",{},l.actors?.length?l.actors.map(a=>a.name+" · "+Object.keys(a.tracks).length+" tracks").join("  /  "):l.link?"Follows "+l.link.name:l.kind+"  ·  "+l.keys.length+" keys")))),
      corrected?h("small",{},"Adjusted background keyframes from seconds to percentages to span the full clip."):null,
      h("small",{},correcting?"Review the proposed source before running. You can undo it.":"Creates a new composition. You can undo the change before leaving the tab."));
    const actions=[button("Cancel",()=>modal.remove()),
      button(correcting?"Apply and test":"Preview plan",()=>apply(false),{main:!r.export})];
    if(!correcting)actions.push(button("Apply and export",()=>apply(true),{main:!!r.export}));
    const modal=ctx.dialog(correcting?"Review the correction":"Director’s plan",body,actions);
  }
  function accept(r){
    if(!alive()||r.rev!==project().rev||r.created!==project().created){issue("Project changed. Ask again.");return;}
    if(running&&r.op!=="cancel"){issue("Finish or cancel the current export first.");return;}
    const actions={
      cinematic:()=>lens.show(r.cinematic,false,r.cameraPanel),cinematicTune:()=>lens.show(doc.cinematic,true),cinematicOff:()=>changeLook(undefined),
      cinema:pure.open,program:()=>pure.review(r),lantern:pure.study,inspectCode:pure.inspect,
      poses:()=>poses(r),separation:()=>separate(r),mesh:()=>characters(0,"mesh"),joints:()=>characters(0,"joints"),skeleton:()=>characters(0,true),characters:()=>characters(),open:()=>prompt.focus(),compose:()=>stagePlan(r),repair:()=>stagePlan(r),run:()=>run(true),pause,
      import:()=>imports.click(),library,save:()=>save(),copy:()=>save(true),exports:()=>history(),
      openJS:()=>sourceInput.click(),saveJS:downloadCode,export:exportVideo,reference:guide,layers:()=>tab(true),
      append:()=>history(null,"append"),download:()=>history(null,"download"),cancel:()=>{if(running)cancel.click();},
      code:()=>tab(false),undo:()=>{if(undo)back.click();else issue("There is no Director edit to undo.");},
      insert:()=>{
        if(doc.images.length>=12){issue("Use up to 12 images.");return;}
        doc.images.push(r.image);refreshImages();
      },
      format:()=>{
        if(r.value.includes(":"))aspect.value=r.value;
        else if(r.value.endsWith("fps"))fps.value=parseInt(r.value,10);
        else if(r.value.endsWith("p"))size.value=parseInt(r.value,10);
        else duration.value=parseFloat(r.value);
        duration.onchange();
      },
      next:()=>scrub(frame+1),previous:()=>scrub(frame-1),
      seek:()=>{scrub(r.frame);if(!player)run(false);},
      load:()=>{
        const saved=docs().find(x=>x.title.toLowerCase()===r.title),i=examples.findIndex(x=>x.title.toLowerCase()===r.title);
        if(saved)replace(saved);else if(i>=0)replace(preset(i),true);else issue("Choose a scene in New / open.");
      }
    };
    if(Object.hasOwn(actions,r.op))actions[r.op]();else issue("Unknown AnimCode action.");
  }
  root.directorContext=context;
  root.acceptDirection=accept;
  const header=box("ac-top",box("ac-brand",icon("code",24),h("h1",{},"AnimCode")),name,chooser,
    button("Save",()=>save()),button("Save copy",()=>save(true),{quiet:true}),button("Exports",()=>history(),{icon:"film"}),
    button("Export MP4",exportVideo,{main:true}));
  const monitor=box("ac-monitor",box("ac-row",h("strong",{},"Preview"),sceneName,lookButton,button("Separate",()=>separate(),{quiet:true,title:"Character separation and depth order"}),button("Poses",()=>poses(),{quiet:true,title:"Multi-Pose Characters and AI Inbetweening"}),button("Check frames",pure.inspect,{quiet:true})),screen,
    box("ac-transport",button("−1",()=>scrub(frame-1),{title:"Previous frame"}),play,button("+1",()=>scrub(frame+1),{title:"Next frame"}),seek,counter),
    progressRow,box("ac-params",aspect,size,fps,box("ac-duration",duration,h("span",{},"sec")),sound));
  const assets=box("ac-assets",box("ac-row",h("strong",{},"Images"),button("From project",library,{icon:"image"}),button("Import",()=>imports.click()),imports),tray);
  const editor=box("ac-editor",box("ac-row",icon("code",17),codeTab,layerTab,h("strong",{}),button("Reference",guide,{quiet:true}),button("Run",()=>run(),{icon:"play",main:true})),
    codeBox,panel,error,box("ac-bottom",note,box("ac-files",sourceInput,button("Open JS",()=>sourceInput.click(),{quiet:true}),button("Save JS",downloadCode,{quiet:true})),count));
  root.append(header,director,box("ac-columns",box("ac-left",monitor,assets),editor));
  root.dispose=()=>{closed=true;separation.close();lens.close();pure.close();resize.disconnect();cancelled=true;stop();exporter?.stop();};
  settings();
  if(!draft||examples.some(x=>x.code===doc.code)||readLayers(doc.code)){
    requestAnimationFrame(()=>{if(alive())run(!matchMedia("(prefers-reduced-motion: reduce)").matches);});
  }else status("Review the code and press Run");
  return root;
}
