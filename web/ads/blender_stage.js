import {h,btn} from "./ui.js";

const row=(...kids)=>h("div",{cls:"dc-row"},kids);
const grid=(...kids)=>h("div",{style:{display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(126px,100%),1fr))",gap:"9px"}},kids);
const group=(title,...kids)=>h("details",{},h("summary",{},title),...kids);
const small=text=>h("small",{},text);
const labelled=(text,el)=>h("label",{style:{display:"grid",minWidth:0,gap:"4px"}},small(text),el);
const label=x=>x.startsWith("glb:")?x.slice(4,-17):x[0].toUpperCase()+x.slice(1);
const savedLinks=(ctx,assets)=>row(...Object.entries(assets||{}).map(([name,path])=>
  h("a",{cls:"ads-btn",href:ctx.media(path),download:path.split("/").pop()},name)));
const part=()=>({shape:"box",position:[0,0,0],rotation:[0,0,0],size:[1,1,1],color:"#e99a57"});

export function blenderCard(ctx,stamp,r,chat){
  const post=data=>ctx.post("/ads/api/director/blender_run",{...stamp,id:r.shot,...data});
  const card=h("div",{cls:"dc-work"}),fields=h("div",{style:{display:"grid",gap:"10px"}});
  const output=grid(),actions=row(),info=h("small",{role:"status"}),prior=ctx.S.data.project.shots[r.shot].takes;
  const note=h("textarea",{rows:2,maxlength:1500,placeholder:"Describe a change, e.g. add a brass telescope made of Sculta parts and orbit slowly.","aria-label":"Direct the 3D scene"});
  const edit=h("fieldset",{style:{minWidth:0,border:0,padding:0,margin:0,display:"grid",gap:"10px"}});
  const spec=r.schema.properties,actorSpec=spec.actors.items.properties;
  const refs=r.references||[],reports=new Map((r.reconstruction||[]).map(x=>[x.id,x]));
  if(r.characterMode)note.placeholder="Try “Reconstruct the cast for "+r.shot+"” or “Give the father glasses and a gentle nod.”";
  let scene=structuredClone(r.scene),pending=false,activeActor=r.characterMode?scene.actors.findIndex(a=>a.kind==="character"):-1;
  function reset(){
    output.replaceChildren();
    info.textContent="Preview the opening, midpoint and end. The cut stays unchanged.";
    actions.replaceChildren(btn("Preview frames",{main:true,onclick:()=>run("preview")}));
  }
  function field(title,obj,key,rule,changed){
    const choices=rule.enum;
    const el=choices?h("select",{},choices.map(v=>h("option",{value:v},key==="clip"&&v!=="none"?v.slice(0,-17):label(v)))):
      rule.type==="boolean"?h("select",{},h("option",{value:"true"},"On"),h("option",{value:"false"},"Off")):
      key==="name"?h("input",{type:"text",maxlength:28,pattern:"[a-zA-Z0-9 _\\-]{1,28}",required:true}):
      h("input",{type:rule.pattern?"color":"number",required:true,min:rule.minimum,max:rule.maximum,step:rule.type==="integer"?1:"any"});
    el.style.cssText="min-width:0;width:100%;box-sizing:border-box";
    el.value=String(obj[key]);
    el.addEventListener("input",()=>{
      obj[key]=rule.type==="boolean"?el.value==="true":choices||rule.pattern?el.value:el.valueAsNumber;
      changed?.();reset();
    });
    return labelled(title,el);
  }
  function point(name,a,rule){
    return grid(...["X","Y","Z"].map((x,i)=>field(name+" "+x,a,i,rule.items)));
  }
  function reconstruction(profile,i){
    if(!refs.length)return small("Approve a Library portrait or full-length image of one person to enable AI reconstruction.");
    const attached=refs.find(x=>x.sha===profile.source);
    const select=h("select",{"aria-label":"Approved person",style:{width:"100%",minWidth:0}},refs.map(x=>
      h("option",{value:x.id},x.name+" · v"+x.version+(x.linked?" · in shot":""))));
    select.value=attached?.id||refs.find(x=>x.linked&&x.name===profile.name)?.id||refs[0].id;
    const image=h("img",{style:{width:"68px",height:"98px",objectFit:"contain",background:"rgba(0,0,0,.24)",borderRadius:"7px"}});
    const details=small("");
    const mode=h("select",{"aria-label":"Reconstruction method"},h("option",{value:"auto"},"Auto · approved views"),
      h("option",{value:"multi"},"Multi-view · Qwen + SAM"),h("option",{value:"single"},"Single view"));
    const sources=row();
    const selected=()=>refs.find(x=>x.id===select.value);
    function update(){
      const x=selected();
      image.src=ctx.media(x.file,256);image.alt=x.name;
      sources.replaceChildren(...Object.entries(x.views||{}).map(([label,view])=>h("div",{},h("img",{src:ctx.media(view.file,256),alt:label,style:{width:"54px",height:"72px",objectFit:"contain",display:"block"}}),small(label+" · v"+view.version))));
      const report=reports.get(x.id);
      details.textContent=[x.height?x.height+" cm":"Height estimated",attached===x?(profile.views&&profile.views!=="none"?"Multi-view fit":"Single-view fit"):"",report?.angles?.join(" / "),report?.headFraction?"Head ≈ "+Math.round(report.headFraction*100)+"% of figure":"",...(report?.warnings||[])].filter(Boolean).join(" · ");
    }
    select.addEventListener("change",update);update();
    return h("div",{style:{display:"grid",gap:"8px",padding:"12px",border:"1px solid currentColor",borderColor:"color-mix(in srgb, currentColor 16%, transparent)",borderRadius:"10px"}},
      h("strong",{},"AI character reconstruction"),
      h("div",{style:{display:"grid",gridTemplateColumns:"68px minmax(0,1fr)",gap:"12px",alignItems:"center"}},image,
        h("div",{style:{display:"grid",gap:"6px"}},select,details,
          mode,btn("Reconstruct from image",{onclick:()=>run("reconstruct",{actor:i,ref:selected().id,sha:selected().sha,mode:mode.value})}))),sources,
      !attached&&profile.source&&profile.source!=="none"?small("The original reference is no longer approved. The saved design remains editable."):null,
      small("Local vision fits the approved views to a stylized rig and keeps the performance. For a turntable, choose Spin with a locked camera."));
  }
  function performance(a,i){
    const profile=a.character[0],props=actorSpec.character.items.properties;
    const design=(k,title)=>field(title,profile,k,props[k]);
    const bank=Object.entries(r.cast||{});
    const actions=bank.map(([name,member])=>btn(name,{onclick:()=>{
      a.height=member.height;a.color=member.color;Object.assign(profile,member.look);activeActor=i;paint();
    }}));
    const file=h("input",{type:"file",accept:".bvh","aria-label":"Import BVH motion",style:{width:"100%",maxWidth:"100%"}});
    file.addEventListener("change",()=>run("motion",{file,i}));
    return h("div",{style:{display:"grid",gap:"9px",padding:"12px 0"}},
      reconstruction(profile,i),
      actions.length?group("Reuse cast",row(...actions)):null,
      grid(design("name","Name"),design("style","Hairstyle"),design("outfit","Wardrobe"),design("build","Build")),
      grid(design("skin","Skin"),design("eyes","Eyes"),design("hair","Hair"),design("trim","Trim")),
      props.headScale?group("Face, fit and accessories",
        props.jaw?grid(design("jaw","Jaw width"),design("shoulders","Shoulder span"),design("depth","Torso depth"),design("nape","Hair at nape"),design("packScale","Backpack size")):null,
        grid(design("headScale","Head scale"),design("faceWidth","Face width"),design("eyeSpacing","Eye spacing"),
          design("facialHair","Facial hair"),design("glasses","Glasses"),design("sleeves","Sleeves"),
          design("lower","Trousers or skirt"),design("footwear","Footwear"),design("shoeColor","Shoe color"),
          design("watch","Watch wrist"),design("bag","Bag"),design("scarf","Scarf")),
        small("Classic footwear uses the trim color. Watch wrist follows the character’s own left and right.")):null,
      h("strong",{},"Performance"),
      grid(design("expression","Opening expression"),design("finish","Closing expression"),design("gaze","Gaze"),design("intensity","Strength · 0 to 1"),design("blink","Blink"),design("framing","Framing")),
      group("RGB MoCap · Body motion",
        small("Import a Generic / Blender BVH, up to 16 MiB. Choose Capture under Motion to use a saved clip. Facial acting stays separate."),
        file,grid(design("clip","Motion clip"),design("offset","Start · seconds"),design("speed","Speed"),design("loop","Loop"),design("travel","Root travel")),
        small("Turn off root travel to use only the shot path for horizontal movement.")));
  }
  function paint(){
    const f=(k,title)=>field(title,scene,k,spec[k]);
    fields.replaceChildren(grid(f("set","Set"),f("light","Lighting"),f("camera","Camera"),f("quality","Quality")),
      group("Camera and continuity",grid(f("lens","Lens · mm"),f("angle","Orbit angle °"),f("elevation","Elevation °"),f("distance","Distance · m"),
        field("Focus on actor",scene,"focus",{enum:scene.actors.map((a,i)=>String(i))},()=>{scene.focus=Number(scene.focus);}),
        f("seed","Set seed")),small("Actor numbers start at 0. Reuse the seed to keep the environment.")));
    scene.actors.forEach((a,i)=>{
      const af=(k,title)=>field(title,a,k,actorSpec[k]);
      const change=()=>{
        if(a.kind!=="character"&&(!["still","spin","bounce","hover","launch","walk","wave"].includes(a.motion)||a.kind!=="robot"&&["walk","wave"].includes(a.motion)))a.motion="still";
        activeActor=i;
        a.character=a.kind==="character"?[structuredClone(r.characterDefault)]:[];
        a.parts=a.kind==="assembly"?[part()]:[];
        paint();
      };
      const box=group(i+" · "+(a.character?.[0]?.name||label(a.kind))+" · "+label(a.motion),
        grid(field("Model",a,"kind",actorSpec.kind,change),field("Motion",a,"motion",
          {enum:actorSpec.motion.enum.filter(m=>a.kind==="character"||["still","spin","bounce","hover","launch"].includes(m)||a.kind==="robot"&&["walk","wave"].includes(m))},()=>{
            box.querySelector("summary").textContent=i+" · "+(a.character?.[0]?.name||label(a.kind))+" · "+label(a.motion);
          }),
          af("height","Height · m"),af("heading","Heading °"),af("color",a.kind==="character"?"Top color":"Accent")),
        point("Start",a.start,actorSpec.start),point("End",a.end,actorSpec.end));
      if(i===activeActor)box.open=true;
      if(a.kind==="character")box.append(performance(a,i));
      if(a.kind==="assembly"){
        const ps=actorSpec.parts.items.properties;
        for(const [j,p] of a.parts.entries())box.append(group("Part "+(j+1)+" · "+p.shape,
          grid(field("Shape",p,"shape",ps.shape),field("Color",p,"color",ps.color)),
          point("Size",p.size,ps.size),point("Position",p.position,ps.position),point("Rotation °",p.rotation,ps.rotation),
          a.parts.length>1?btn("Remove part",{onclick:()=>{a.parts.splice(j,1);paint();}}):null));
        if(a.parts.length<24)box.append(btn("Add part",{onclick:()=>{a.parts.push(part());paint();}}));
      }
      if(scene.actors.length>1)box.append(btn("Remove actor",{quiet:true,onclick:()=>{scene.actors.splice(i,1);scene.focus=0;paint();}}));
      fields.append(box);
    });
    if(scene.actors.length<8)fields.append(row(btn("Add actor",{onclick:()=>{
      activeActor=scene.actors.length;
      const human=r.characterMode&&r.characterDefault;
      const x=Math.min(30,Math.max(...scene.actors.map(x=>x.start[0]))+1);
      scene.actors.push({kind:human?"character":"sphere",height:human?1.7:1,heading:0,color:"#fcaa32",motion:"still",start:[x,0,0],end:[x,0,0],parts:[],character:human?[{...human,name:"Actor "+(activeActor+1)}]:[]});paint();
    }})));
    reset();
  }
  const file=h("input",{type:"file",accept:".glb","aria-label":"Import GLB",style:{width:"100%",maxWidth:"100%"}});
  file.addEventListener("change",()=>run("upload"));
  edit.append(fields,group("Import a 3D model",small("Self-contained GLB with embedded textures, up to 16 MiB. Available to this project’s Director."),file),
    note,row(btn("Direct with AI",{onclick:()=>run("design")}),btn("Restore proposal",{quiet:true,onclick:()=>{scene=structuredClone(r.scene);paint();}})));
  async function run(op,target){
    if(pending||!chat.current())return;
    if(op==="design"&&!note.value.trim()){note.focus();return;}
    if(op==="upload"&&!file.files.length)return;
    for(const input of fields.querySelectorAll("input"))if(!input.checkValidity()){
      for(let node=input.parentElement;node;node=node.parentElement)if(node.tagName==="DETAILS")node.open=true;
      input.reportValidity();return;
    }
    pending=true;
    chat.lock(true,"Blender Stage · "+op);
    edit.disabled=true;
    info.textContent=op==="design"?"The Director is planning your scene…":"Preparing…";
    try{
      if(op==="design"||op==="reconstruct"){
        if(op==="reconstruct")info.textContent="Fitting the approved image with local vision…";
        const {proposal}=await post({op,message:op==="design"?note.value.trim():"",scene,...target});
        for(const row of proposal.reconstruction||[])reports.set(row.id,row);
        if(op==="reconstruct")activeActor=target.actor;
        if(!chat.here())return;
        scene=proposal.scene;paint();info.textContent="Updated by the Director. Review before rendering.";return;
      }
      if(op==="upload"||op==="motion"){
        const f=(target?.file||file).files[0];
        if(!f)return;
        if(f.size>16*1024*1024)throw Error("Choose a file up to 16 MiB.");
        const data=await new Promise((resolve,reject)=>{
          const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(",")[1]);reader.onerror=()=>reject(Error("Cannot read the model."));reader.readAsDataURL(f);
        });
        if(op==="motion"){
          const result=await post({op,confirm:"IMPORT_MOTION",label:f.name.replace(/\.bvh$/i,""),data});
          const clips=actorSpec.character.items.properties.clip.enum;
          if(!clips.includes(result.motion))clips.push(result.motion);
          activeActor=target.i;
          const actor=scene.actors[target.i];
          actor.character[0].clip=result.motion;
          actor.motion="capture";paint();
          info.textContent="Imported "+result.frames+" frames at "+result.fps+" fps. Capture selected.";
          return;
        }
        const {model}=await post({op,confirm:"ADD_MODEL",label:f.name.replace(/\.glb$/i,""),data});
        if(!actorSpec.kind.enum.includes(model))actorSpec.kind.enum.push(model);
        Object.assign(scene.actors[scene.focus],{kind:model,motion:"still",parts:[],character:[]});paint();return;
      }
      const {token}=await post({op,scene,confirm:op==="guide"?"SAVE_H3_MOTION":undefined});
      const stop=btn("Stop",{onclick:async()=>{try{await post({op:"stop",token});stop.disabled=true;}catch(e){info.textContent=e.message;}}});
      const bar=h("progress",{value:0,max:1,"aria-label":"Frames rendered"});
      actions.replaceChildren(bar,stop);
      while(chat.here()){
        await new Promise(resolve=>setTimeout(resolve,900));
        const status=await post({op:"status",token});
        info.textContent=status.stage+" · "+status.done+" / "+status.total;
        bar.max=status.total;bar.value=status.done;
        if(status.state==="failed")throw Error(status.error);
        if(status.stage==="Saving")stop.disabled=true;
        if(status.state!=="done")continue;
        if(!chat.here())return;
        const data=status.result;
        if(op==="preview"){
          output.replaceChildren(...data.images.map((image,i)=>h("img",{src:"data:image/jpeg;base64,"+image,alt:["Opening","Midpoint","End"][i],style:{width:"100%",borderRadius:"7px"}})));
          info.textContent="H3 will use the movement cues. The approved artwork and current cut stay unchanged.";
          actions.replaceChildren(btn("Save H3 motion guide",{main:true,onclick:()=>run("guide")}));
          actions.scrollIntoView?.({block:"nearest"});
        }else{
          await chat.done(r.shot+" · H3 motion guide saved");
          review(data);
        }
        break;
      }
    }catch(error){reset();info.textContent=error.message;}
    finally{edit.disabled=false;pending=false;if(chat.here())chat.lock(false);}
  }
  function review(data){
    if(ctx.S.name!==stamp.name||ctx.S.data?.project?.created!==stamp.created)return;
    const player=h("video",{controls:true,playsinline:true,loop:true,src:ctx.media(data.file),
      style:{width:"100%",maxHeight:"48vh",borderRadius:"8px"}});
    const open=btn("Review H3 clip",{main:true,onclick:async()=>{
      const {openGuidedClip}=await import("./shot.js");
      dialog.remove();
      if(ctx.S.name===stamp.name&&ctx.S.data?.project?.created===stamp.created)await openGuidedClip(ctx,r.shot);
    }});
    const dialog=ctx.dialog(r.shot+" · Motion guide "+data.guide,
      h("div",{cls:"dc-work"},player,savedLinks(ctx,data.assets),h("p",{},data.cue),
        h("small",{},"H3 receives these cues alongside your prompt. Timing is approximate. No 3D frames are sent.")),
      [btn("Close",{onclick:()=>dialog.remove()}),open],{stay:true});
  }
  card.append(small((r.blender?"Blender detected":"Blender missing")+"  ·  "+(r.sculta?"Sculta detected":"Sculta unavailable")+"  ·  "+r.frames+" frames"),
    edit,output,info,actions);
  for(const g of (ctx.S.data.project.shots[r.shot].motion_guides||[]).filter(g=>g.assets?.["scene.blend"])){
    card.append(group("Motion guide "+g.n+" · Project files",savedLinks(ctx,g.assets)));
  }
  for(const t of prior.filter(t=>t.provenance?.engine==="Blender Stage"&&t.provenance.assets).reverse()){
    const details=group("Take "+t.n+" · Project files",savedLinks(ctx,t.provenance.assets));
    card.append(details);
  }
  paint();
  return card;
}
