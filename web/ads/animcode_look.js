import {cameraAt,cameraKeys} from "./animcode_camera.js";
import {h,btn} from "./ui.js";
import {engine} from "./animcode_engine.js";
import {readLayers} from "./animcode_layers.js";

const choices={look:["anime realistic","neutral","moonlight","amber"],subject:["tracked","orbit","none"],
  surface:["glass","lake","off"],material:["gold","copper","sapphire","pearl"]};
const defaults={look:"anime realistic",subject:"tracked",surface:"glass",material:"gold",
  roughness:38,metallic:52,scale:50,shafts:42,haze:18,bloom:22,focus:25,exposure:50,lightX:14,lightY:10,ripples:36,wind:30};
const labels={look:"Color grade",subject:"3D geometry",material:"Material",surface:"Water",roughness:"Roughness",
  metallic:"Metallic",scale:"Object scale",shafts:"Light shafts",haze:"Haze",bloom:"Bloom",focus:"Edge softness",
  exposure:"Exposure",lightX:"Light X",lightY:"Light Y",ripples:"Ripples",wind:"Wind"};
const title=k=>k[0].toUpperCase()+k.slice(1);
const box=(cls,...kids)=>h("div",{cls},kids);
const button=(text,onclick,main=false)=>btn(text,{onclick,main});
const clamp=n=>Math.min(100,Math.max(0,Math.round(n)));
const marker="// AnimCode cinematic settings ";
export function scriptText(doc){
  return (doc.cinematic?marker+JSON.stringify(doc.cinematic)+"\n":"")+doc.code;
}
export function unpackScript(src){
  if(!src.startsWith(marker))return {code:src,cinematic:undefined};
  const cut=src.indexOf("\n");
  const cinematic=JSON.parse(src.slice(marker.length,cut));
  if(!cinematic||Object.keys(cinematic).some(k=>k!=="camera"&&!Object.hasOwn(defaults,k))||
    Object.keys(defaults).some(k=>choices[k]?!choices[k].includes(cinematic[k]):
      !Number.isInteger(cinematic[k])||cinematic[k]<0||cinematic[k]>100))throw Error("Invalid cinematic settings.");
  if("camera" in cinematic)cinematic.camera=cameraKeys(cinematic.camera);
  return {cinematic,code:src.slice(cut+1)};
}

export function lookDialog(ctx,io){
  let modal,job,token=0,timer;
  function close(){
    clearTimeout(timer);token++;job?.stop();job=null;modal?.remove();modal=null;
  }
  function show(settings,tune=false,cameraPanel=false){
    close();io.pause();
    const doc=io.doc(),cfg={...defaults,...(settings||doc.cinematic)},fields={};
    if(cfg.camera)cfg.camera=cameraKeys(cfg.camera);
    const preview=h("canvas",{width:960,height:540,"aria-label":"Cinematic frame"});
    const report=h("p",{role:"status"},"Preview a frame in WebGL 2 before applying.");
    const tracked=readLayers(doc.code)?.some(l=>l.kind==="butterfly"&&l.visible);
    let at=Math.round((doc.frames-1)*.5),enabled=io.ready(),matched="";
    const frame=h("input",{type:"range","aria-label":"Cinematic frame number",min:0,max:doc.frames-1,value:at});
    const readout=h("span",{},(at/doc.fps).toFixed(2)+" s");
    const note=h("small",{});
    const apply=button("Apply to copy",()=>{
      if(matched!==JSON.stringify(cfg))return;
      close();io.apply({...cfg});
    },true);
    apply.disabled=true;
    function control(k){
      const label=labels[k];
      const input=choices[k]?h("select",{"aria-label":label},choices[k].map(v=>h("option",{value:v},title(v)))):
        h("input",{type:"range",min:0,max:100,"aria-label":label});
      const value=h("output",{});
      fields[k]=()=>{input.value=cfg[k];value.textContent=choices[k]?"":cfg[k];};
      fields[k]();
      input.oninput=()=>{
        cfg[k]=choices[k]?input.value:Number(input.value);fields[k]();schedule();
      };
      return h("label",{},box("ac-gpu-label",label,value),input);
    }
    function sync(){
      for(const update of Object.values(fields))update();
      note.textContent=cfg.subject==="tracked"?(tracked?"Tracked wings follow the butterfly layer and any fingertip contact.":"Tracked needs a visible butterfly layer. Choose Orbit for a separate 3D object."):
        cfg.subject==="orbit"?"Orbit places a metal sculpture at the center of the frame.":"Lighting and water only.";
    }
    const grid=box("ac-gpu-controls",...["look","surface","subject","material","exposure","focus","lightX","lightY","shafts","haze","bloom","scale","roughness","metallic","ripples","wind"].map(control));
    const auto=button("Auto balance",()=>render(true));
    const renderNow=button("Preview frame",()=>render(false));
    const layers=readLayers(doc.code)||[],targets=new Set(["frame"]);
    for(const l of layers){
      if(!l.visible)continue;
      if(l.kind==="butterfly")targets.add("butterfly");
      for(const actor of l.actors||[]){
        targets.add("face "+actor.name);
        if(actor.pins.tip&&actor.pins.elbow&&actor.pins.wrist)targets.add("hand "+actor.name);
      }
    }
    const keys=box("ac-key-strip"),lens=box("ac-gpu-controls");
    const check=button("Check framing",()=>render(false,true));
    const camera=box("ac-camera",keys,lens,check);
    const warning=h("small",{cls:"ac-framing",role:"status"});
    const tabs=box("ac-look-tabs",button("Lighting",()=>tab(false)),button("Camera",()=>tab(true)));
    const pane=box("ac-look-pane",tabs,grid,camera);
    function tab(active){
      grid.hidden=active;camera.hidden=!active;
      [...tabs.children].forEach((el,i)=>el.setAttribute("aria-pressed",String(active===!!i)));
    }
    tab(cameraPanel);
    const stamp=()=>Number((at*100/Math.max(1,doc.frames-1)).toFixed(3));
    const jump=time=>{
      at=Math.round((doc.frames-1)*time/100);
      frame.value=at;readout.textContent=(at/doc.fps).toFixed(2)+" s";
      refresh(time);schedule();
    };
    function refresh(selected){
      const rows=cfg.camera||[];
      check.disabled=!rows.length||![...targets].some(t=>t.startsWith("face "));
      const current=rows.find(k=>k.time===selected)||
        rows.find(k=>Math.round(k.time*(doc.frames-1)/100)===at);
      keys.replaceChildren(...rows.map(k=>{
        const pick=button(k.time+"%",()=>jump(k.time));
        pick.setAttribute("aria-pressed",String(k===current));
        pick.title=title(k.target)+" · "+k.zoom+"%";
        return pick;
      }));
      const {aim,...interpolated}=cameraAt(rows,stamp());
      const key=current||{...interpolated,time:stamp()};
      function add(){
        cfg.camera=cameraKeys([...rows,key]);
        refresh(key.time);schedule();
      }
      const set=button("Set key",add);
      set.disabled=!!current||rows.length>=16;
      const remove=button("Delete key",()=>{
        cfg.camera=rows.filter(k=>k!==current);
        if(!cfg.camera.length)delete cfg.camera;
        refresh();schedule();
      });
      remove.disabled=!current;
      const controls=Object.entries({zoom:"Zoom",blur:"Focus blur",x:"Center X",y:"Center Y"}).map(([k,label])=>{
        const value=h("output",{},Math.round(key[k])+"%");
        const input=h("input",{type:"range","aria-label":label,min:k==="zoom"?100:0,max:k==="zoom"?250:100,value:Math.round(key[k])});
        input.disabled=!current;
        input.oninput=()=>{key[k]=Number(input.value);value.textContent=key[k]+"%";schedule();};
        return h("label",{},box("ac-gpu-label",label,value),input);
      });
      const missing=!targets.has(key.target);
      const target=h("select",{"aria-label":"Focus target"},[...new Set([...targets,key.target])].map(t=>
        h("option",{value:t},title(t)+(targets.has(t)?"":" · unavailable"))));
      target.value=key.target;target.disabled=!current;
      target.onchange=()=>{key.target=target.value;refresh(key.time);schedule();};
      const hint=missing?"Target unavailable. Focus follows the frame center.":current?
        "Focus follows the target. Zoom in to move the frame center.":"Scrub to a frame and set a key, or select a key above.";
      lens.replaceChildren(set,remove,...controls,h("label",{cls:"ac-wide"},"Focus target",target),h("small",{cls:"ac-wide"},hint));
    }
    refresh();
    const body=box("ac-gpu",box("ac-gpu-view",preview,box("ac-row",frame,readout),report,warning,note),pane);
    const actions=[button("Cancel",close),button("Reset",()=>{delete cfg.camera;Object.assign(cfg,defaults);refresh();schedule();})];
    if(doc.cinematic)actions.push(button("Disable",()=>{close();io.disable();}));
    modal=ctx.dialog("Cinematic Engine",body,[...actions,renderNow,auto,apply],{stay:true});
    modal.querySelector(".ads-dialog").classList.add("ac-gpu-dialog");
    sync();
    function cancel(){
      token++;clearTimeout(timer);job?.stop();job=null;apply.disabled=true;matched="";
    }
    function schedule(){
      cancel();warning.textContent="";sync();
      if(enabled){
        report.textContent="Updating preview…";
        timer=setTimeout(()=>render(false),260);
      }
    }
    frame.oninput=()=>{at=Number(frame.value);readout.textContent=(at/doc.fps).toFixed(2)+" s";refresh();schedule();};
    function measure(bitmap){
      const tmp=new OffscreenCanvas(120,72),g=tmp.getContext("2d");
      g.drawImage(bitmap,0,0,120,72);bitmap.close();
      const p=g.getImageData(0,0,120,72).data;
      let y=0,hot=0;
      for(let j=0;j<p.length;j+=4){
        const l=p[j]*.2126+p[j+1]*.7152+p[j+2]*.0722;
        y+=l;hot+=Number(l>=248);
      }
      return [y/(120*72),hot/(120*72)];
    }
    async function render(balance,scan=false){
      cancel();enabled=true;
      const id=token;
      let info="";
      report.textContent=balance?"Measuring highlights and exposure…":"Drawing frame…";
      try{
        const start=()=>engine(io.root,{...doc,cinematic:{...cfg}},ctx.media);
        job=start();
        if(balance){
          const sample=async()=>{
            const list=[];
            for(const fraction of [.1,.5,.9]){
              const bitmap=await job.render(Math.round((doc.frames-1)*fraction));
              if(id!==token){bitmap.close();throw Error("Cancelled");}
              list.push(measure(bitmap));
            }
            const mean=list.reduce((s,p)=>s+p[0],0)/3,hot=Math.max(...list.map(p=>p[1]));
            return {mean,hot,loss:Math.abs(mean-121)+Math.max(0,hot-.018)*400};
          };
          const before=await sample();
          if(id!==token)return;
          const original={...cfg};
          const delta=Math.min(10,Math.max(-10,(121-before.mean)*.68-before.hot*110));
          cfg.exposure=clamp(cfg.exposure+delta);
          if(before.hot>.018)cfg.bloom=clamp(cfg.bloom*.65);
          job.stop();job=start();
          const after=await sample();
          if(id!==token)return;
          if(after.loss>=before.loss){
            Object.assign(cfg,original);job.stop();job=start();info="Kept the original exposure. ";
          }else info="Exposure "+original.exposure+" → "+cfg.exposure+". ";
          sync();
          info+="3 frames checked. ";
        }
        let issue="";
        if(scan&&!check.disabled){
          const times=cfg.camera.map(k=>k.time);
          const poses=[...new Set([0,...times,100])];
          const between=poses.slice(1).map((t,i)=>(t+poses[i])/2);
          const frames=[...new Set([...poses,...between].map(t=>Math.round(t*(doc.frames-1)/100)))].sort((a,b)=>a-b);
          let count=0;
          for(const f of frames){
            report.textContent="Checking framing · "+(++count)+" / "+frames.length;
            const sample=await job.render(f);
            sample.close();
            if(id!==token)return;
            if(job.warning&&!issue)issue=(f/doc.fps).toFixed(2)+" s · "+job.warning;
          }
          info+=count+" framing samples checked. ";
        }
        const bitmap=await job.render(at);
        if(id!==token){bitmap.close();return;}
        preview.width=bitmap.width;preview.height=bitmap.height;
        preview.getContext("2d").drawImage(bitmap,0,0);bitmap.close();
        report.textContent=info+"WebGL 2 · "+title(cfg.look)+" · "+doc.title;
        warning.textContent=job.warning||(issue?"First warning at "+issue:"");
        matched=JSON.stringify(cfg);apply.disabled=false;
      }catch(e){if(id===token)report.textContent=e.message;}
      finally{if(id===token){job?.stop();job=null;}}
    }
    if(enabled)render(tune,cameraPanel);
  }
  return {show,close};
}
