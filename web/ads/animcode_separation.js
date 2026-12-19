import {h,btn} from "./ui.js";
import {cutPlates} from "./animcode_matte.js";
const box=(cls,...kids)=>h("div",{cls},kids);
const button=(text,onclick,main=false)=>btn(text,{onclick,main});
const option=(text,value)=>h("option",{value},text);
const colors=["#54cfbc","#ffae70","#b7a3ff","#f58090","#85baff","#cbd468"];

export function separationEditor(ctx,io){
  let modal,token=0;
  function close(){token++;modal?.remove();modal=null;}
  function show(rows,images,command={},chosen){
    close();
    const available=rows.filter(l=>l.kind==="art"&&l.actors?.length);
    const layer=chosen||available.find(l=>l.actors.some(a=>a.name.toLowerCase()===command.actor?.toLowerCase()))||available[0];
    if(!layer)return io.issue("Open Characters and mark both eyes on each actor first.");
    const cast=layer.actors,asset=images[Number(layer.content)],version=token;
    if(!asset)return io.issue("The art layer needs a source image.");
    let selected=command.actor?cast.findIndex(a=>a.name.toLowerCase()===command.actor.toLowerCase()):0;
    if(selected<0)return io.issue("Choose a character on this art layer.");
    let include=true,busy=false,pending=false,plates;
    const points=cast.map(()=>[]);
    const from=h("select",{"aria-label":"Source art"},available.map((a,i)=>option(a.name,i)));
    from.value=available.indexOf(layer);
    from.onchange=()=>show(rows,images,{},available[+from.value]);
    const img=h("img",{alt:"Original art"});
    const canvas=h("canvas",{"aria-label":"Separation preview"});
    const view=h("select",{"aria-label":"Separation view"},["Masks","Selected character","Forearm","Background fill","Original"].map(v=>option(v,v)));
    const note=h("p",{role:"status"}),list=box("ac-cut-list");
    const has=()=>cast.every(a=>a.cut);
    const byDepth=()=>cast.map((_,i)=>i).sort((a,b)=>(cast[b].cut?.z??-b)-(cast[a].cut?.z??-a));
    const selectedActor=()=>cast[selected];
    const canSplit=a=>a.pins.elbow&&a.pins.wrist&&a.pins.tip;
    const front=button("Bring to front",()=>order(true)),back=button("Send to back",()=>order(false));
    const arm=button("Split forearm",()=>setArm(!selectedActor().cut.arm));
    const add=button("Include",()=>{include=true;sync();}),subtract=button("Exclude",()=>{include=false;sync();});
    const undo=button("Undo point",()=>{points[selected].pop();pending=true;sync();});
    const split=button("Separate characters",run);
    const clear=button("Clear separation",clearAll);
    const apply=button("Apply to copy",()=>{if(!pending&&!busy&&io.apply(rows))close();},true);
    function status(text){note.textContent=text;}
    const controls=box("ac-cut-tools",...(available.length>1?[from]:[]),h("strong",{},"Front to back"),list,
      box("ac-pin-row",front,back),arm,h("strong",{},"Refine mask"),
      h("small",{},"Click the artwork to mark what belongs to this actor. Run separation again to use the points."),
      box("ac-pin-row",add,subtract,undo),split);
    modal=ctx.dialog("Character Separation",box("ac-separation",box("ac-cut-view",view,canvas,note),controls),
      [button("Cancel",close),clear,apply],{stay:true});
    modal.querySelector(".ads-dialog").classList.add("ac-cut-dialog");
    function order(toFront){
      const ids=byDepth().filter(i=>i!==selected);
      if(toFront)ids.unshift(selected);else ids.push(selected);
      ids.forEach((i,j)=>{cast[i].cut.z=ids.length-1-j;});
      plates=null;sync();
    }
    function setArm(on){
      if(on&&!canSplit(selectedActor()))return status("Place elbow, wrist and fingertip pins first.");
      selectedActor().cut.arm=on;plates=null;view.value=on?"Forearm":"Masks";sync();
    }
    function clearAll(){
      for(const a of cast){delete a.cut;delete a.mesh;delete a.poses;delete a.poseKeys;}
      points.forEach(p=>p.length=0);plates=null;pending=false;view.value="Original";sync();
      status("Combined artwork restored. Mesh and alternate poses removed. The rig and its motion stay in place.");
    }
    function paint(){
      if(!img.naturalWidth)return;
      const scale=Math.min(1,960/Math.max(img.naturalWidth,img.naturalHeight));
      canvas.width=Math.round(img.naturalWidth*scale);canvas.height=Math.round(img.naturalHeight*scale);
      const g=canvas.getContext("2d"),w=canvas.width,h=canvas.height,mode=view.value;
      if(has())plates??=cutPlates(img,cast,960);
      if(!has()||mode==="Original"||mode==="Masks")g.drawImage(img,0,0,w,h);
      if(has()&&mode==="Background fill")g.drawImage(plates.clean,0,0);
      if(has()&&mode==="Masks"){
        const tmp=new OffscreenCanvas(w,h),pen=tmp.getContext("2d");
        for(const piece of plates.pieces){
          pen.globalCompositeOperation="copy";pen.drawImage(piece.image,0,0);
          pen.globalCompositeOperation="source-in";pen.fillStyle=colors[piece.index];pen.fillRect(0,0,w,h);
          g.globalAlpha=piece.index===selected?.58:.32;g.drawImage(tmp,0,0);
        }
        g.globalAlpha=1;
      }
      if(has()&&(mode==="Selected character"||mode==="Forearm")){
        for(const piece of plates.pieces)if(piece.index===selected&&(mode!=="Forearm"||piece.part==="arm"))g.drawImage(piece.image,0,0);
      }
      for(const [x,y,v] of points[selected]){
        g.beginPath();g.arc(x*w/100,y*h/100,5,0,Math.PI*2);g.fillStyle=v?"#27da90":"#ff605a";g.fill();g.strokeStyle="#fff";g.stroke();
      }
    }
    function sync(){
      const a=selectedActor(),ok=has(),ids=byDepth();
      list.replaceChildren(...ids.map(i=>{
        const pick=button(cast[i].name,()=>{selected=i;view.value="Masks";sync();});
        pick.setAttribute("aria-pressed",String(i===selected));pick.style.borderLeft="4px solid "+colors[i];pick.disabled=busy;
        return pick;
      }));
      add.setAttribute("aria-pressed",String(include));subtract.setAttribute("aria-pressed",String(!include));
      for(const item of [add,subtract,split,from,view])item.disabled=busy;
      arm.disabled=busy||!ok||!canSplit(a);arm.textContent=a.cut?.arm?"Join forearm":"Split forearm";
      arm.title=canSplit(a)?"Separate the pinned forearm":"Place elbow, wrist and fingertip pins first";
      front.disabled=busy||!ok||selected===ids[0];back.disabled=busy||!ok||selected===ids.at(-1);
      undo.disabled=busy||!points[selected].length;clear.disabled=busy||(!ok&&!pending);
      apply.disabled=busy||pending||!img.naturalWidth;
      for(const o of view.options)o.disabled=o.value==="Forearm"?!a.cut?.arm:!ok&&o.value!=="Original";
      if(view.selectedOptions[0]?.disabled)view.value="Original";
      paint();
      status(busy?"Separating locally with SAM 2.1…":pending?"Run separation to update the masks.":!ok?"Start with the existing landmarks.":view.value==="Background fill"?"Estimated fill for small moves. Hidden scenery is approximate.":cast.length+" actors · "+plates?.pieces.length+" moving layers · "+a.name);
    }
    async function run(){
      if(busy)return;
      busy=true;sync();
      try{
        const result=await io.api("separate",{file:asset.file,actors:cast.map((a,i)=>({name:a.name,pins:a.pins,seeds:points[i]}))});
        if(version!==token||!modal?.isConnected)return;
        cast.forEach((a,i)=>a.cut={...result.mattes[i],z:a.cut?.z??cast.length-1-i,arm:a.cut?.arm??false});
        pending=false;plates=null;view.value="Masks";busy=false;sync();
        return true;
      }catch(e){
        if(version===token){busy=false;sync();status(e.message);}
        return false;
      }
    }
    function point(v){
      if(points[selected].length>=24){status("Use up to 24 guide points per actor.");return false;}
      points[selected].push(v);pending=true;sync();return true;
    }
    canvas.onclick=e=>{
      if(busy)return;
      const r=canvas.getBoundingClientRect();
      point([(e.clientX-r.left)*100/r.width,(e.clientY-r.top)*100/r.height,include?1:0]);
    };
    view.onchange=sync;
    img.onload=async()=>{
      if(version!==token)return;
      sync();
      const mode=command.mode;
      if(!mode||mode==="open")return;
      if(mode==="clear")return clearAll();
      if(mode==="point"&&!point(command.point))return;
      if(!has()||mode==="split"||mode==="point")if(!await run())return;
      if(mode==="front"||mode==="back")order(mode==="front");
      if(mode==="splitArm"||mode==="joinArm")setArm(mode==="splitArm");
    };
    img.onerror=()=>status("Could not load the source artwork.");
    apply.disabled=true;split.disabled=true;
    img.src=ctx.media(asset.file);
  }
  return {show,close};
}
