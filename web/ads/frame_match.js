import {h,btn} from "./ui.js";

const row=(...kids)=>h("div",{cls:"dir-row"},kids);
const meta=text=>h("span",{cls:"t-meta"},text);
const option=(value,label)=>h("option",{value},label);
const limit=(n,min,max)=>Math.min(max,Math.max(min,n));
const take=s=>s?.takes.find(t=>t.n===s.kept);
const clock=f=>(f/24).toFixed(2)+" s";

export function frameMatch(ctx,shots){
  const {S,post}=ctx, {project:p,spans}=S.data;
  const stamp={name:p.name,created:p.created,rev:p.rev};
  const saved=p.frame_matches||[];
  const linked=i=>shots.filter(s=>take(s)&&spans[s.id]&&(s.continuity_pins?.[i]||s.uses.some(u=>u.item===i&&["person","place","object"].includes(u.role))));
  const ids=Object.keys(p.library).filter(i=>!p.library[i].turnaround&&linked(i).length>1);
  const approved=i=>p.library[i]?.versions.find(v=>v.n===p.library[i].approved)?.sha256;
  const subject=h("select",{"aria-label":"Shared subject",onchange:()=>load()},ids.map(i=>option(i,p.library[i].name+" · "+linked(i).length+" shots")));
  const stage=h("div",{cls:"fm-stage"}), tools=row(), result=h("div",{role:"status",cls:"t-meta"});
  const note=h("textarea",{rows:2,maxlength:400,"aria-label":"Comparison note",placeholder:"What should stay the same? Which changes are intentional?"});
  const shelf=h("div",{cls:"dir-stack"});
  const wipe=h("input",{type:"range",min:0,max:100,value:50,"aria-label":"Reveal frame A",oninput:blend});
  const merged=h("canvas",{width:960,height:540});
  const overlay=h("details",{cls:"fm-wipe"},h("summary",{},"Compare with a wipe"),merged,row(meta("B"),wipe,meta("A")));
  const root=h("section",{cls:"dir-stack fm"},
    row(h("h3",{},"Match frames"),subject),
    meta("Compare kept source clips before finishing effects. Click a detail in each small frame to center it, then adjust the zoom."),
    stage,overlay,note,tools,result,shelf);
  let sides=[],serial=0,busy=false;
  function valid(r){
    return ids.includes(r.item)&&(approved(r.item)||null)===(r.reference||null)&&r.pair.every(a=>{
      const s=linked(r.item).find(s=>s.id===a.id),t=take(s),sp=spans[a.id];
      return t&&t.n===a.take&&t.sha256===a.sha256&&a.frame>=sp.in_f&&a.frame<sp.out_f;
    });
  }
  function drawShelf(){
    shelf.replaceChildren(h("strong",{},"Saved comparisons · "+saved.length));
    saved.forEach((r,k)=>{
      const current=valid(r);
      shelf.append(h("div",{cls:"fm-entry"},row(
        btn((p.library[r.item]?.name||r.item)+" · "+r.pair.map(a=>a.id).join(" / "),{disabled:!current,onclick:()=>{
          subject.value=r.item; load(r);stage.scrollIntoView({block:"nearest"});
        }}),current?btn("Repair B",{onclick:()=>{
          S.frameMatch=r; S.directorTab="Repair";ctx.renderWork();
          S.root.querySelector(".ads-work").scrollTop=0;
        }}):meta("Source changed · choose new frames"),
        btn("Remove",{quiet:true,onclick:()=>{if(confirm("Remove this saved comparison? Source clips stay intact.")) send("save",{remove:k});}})),
        r.note?meta(r.note):null));
    });
  }
  function blend(){
    if(sides.length!==2)return;
    const g=merged.getContext("2d"),w=merged.width*Number(wipe.value)/100;
    g.drawImage(sides[1].canvas,0,0);
    g.save();g.beginPath();g.rect(0,0,w,merged.height);g.clip();g.drawImage(sides[0].canvas,0,0);g.restore();
    g.fillStyle="#f1c987";g.fillRect(w,0,2,merged.height);
  }
  function changed(){
    serial++; result.textContent=""; refresh();
  }
  function refresh(){
    const ready=sides.length===2&&sides.every(s=>s.ready)&&!busy;
    for(const button of tools.querySelectorAll("button"))button.disabled=!ready;
    blend();
  }
  function pane(index,initial){
    const tag=index?"B":"A", iid=subject.value, candidates=linked(iid);
    const picker=h("select",{"aria-label":tag+" shot",onchange:()=>{
      const next=sides.map(s=>s.data);
      if(next[1-index].id===picker.value) next[1-index]=next[index];
      next[index]={id:picker.value};
      load({pair:next});
    }},candidates.map(s=>option(s.id,s.id+" · Take "+s.kept)));
    const s=p.shots[initial.id], t=take(s), sp=spans[s.id], length=sp.out_f-sp.in_f;
    picker.value=s.id;
    const a={id:s.id,sha256:t.sha256,take:t.n,frame:sp.in_f+Math.floor(length*.15),zoom:1,x:.5,y:.5,...initial};
    const video=h("video",{muted:true,preload:"auto",playsinline:true});
    video.muted=true;
    const canvas=h("canvas",{width:960,height:540,"aria-label":tag+" selected detail"});
    const nav=h("canvas",{width:360,height:202,tabindex:0,"aria-label":tag+" focus point. Use arrow keys to move."});
    const side={data:a,canvas,ready:false,video};
    const readout=meta("Loading frame…"), magnification=meta("");
    const frames=h("input",{type:"range",min:0,max:length-1,step:1,"aria-label":tag+" frame",oninput:()=>jump(+frames.value)});
    frames.value=a.frame-sp.in_f;
    const zoom=h("input",{type:"range",min:1,max:16,step:.25,"aria-label":tag+" zoom",oninput:()=>{a.zoom=+zoom.value;paint();changed();}});
    zoom.value=a.zoom;
    const pin=s.continuity_pins?.[iid];
    side.el=h("div",{cls:"fm-pane"},
      row(h("strong",{},tag),picker,readout),canvas,
      row(btn("−1",{label:tag+" previous frame",onclick:()=>jump(+frames.value-1)}),frames,
        btn("+1",{label:tag+" next frame",onclick:()=>jump(+frames.value+1)})),
      h("div",{cls:"fm-focus"},nav,h("div",{cls:"dir-stack"},magnification,zoom,
        btn("Reset crop",{quiet:true,onclick:()=>{a.zoom=1;a.x=a.y=.5;zoom.value=1;paint();changed();}}))),
      pin?meta(pin.sha256===approved(iid)?pin.state:"Pinned reference changed. Review in Continuity."):null);
    function jump(f){
      f=limit(f,0,length-1); frames.value=f;
      a.frame=sp.in_f+f;side.ready=false;
      readout.textContent=clock(f)+" · "+(f+1)+"/"+length;
      changed();
      if(video.readyState>=1)video.currentTime=(a.frame+.25)/24;
    }
    function paint(){
      magnification.textContent="Zoom · "+a.zoom.toFixed(2)+"×";
      if(!side.ready)return;
      const w=video.videoWidth,h=video.videoHeight,cw=Math.max(1,Math.round(w/a.zoom)),ch=Math.max(1,Math.round(h/a.zoom));
      const x=limit(Math.round(a.x*w-cw/2),0,w-cw),y=limit(Math.round(a.y*h-ch/2),0,h-ch);
      const g=canvas.getContext("2d"),scale=Math.min(canvas.width/cw,canvas.height/ch);
      g.fillStyle="#07090c";g.fillRect(0,0,960,540);
      g.drawImage(video,x,y,cw,ch,(960-cw*scale)/2,(540-ch*scale)/2,cw*scale,ch*scale);
      nav.height=Math.round(nav.width*h/w);
      const n=nav.getContext("2d");
      n.drawImage(video,0,0,nav.width,nav.height);
      n.strokeStyle="#ffcc72";n.lineWidth=4;
      n.strokeRect(x/w*nav.width,y/h*nav.height,cw/w*nav.width,ch/h*nav.height);
      refresh();
    }
    function center(x,y){
      a.x=limit(x,0,1);a.y=limit(y,0,1);
      if(a.zoom===1){zoom.value=2;a.zoom=2;}
      paint();changed();
    }
    nav.onclick=e=>{const r=nav.getBoundingClientRect();center((e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height);};
    nav.onkeydown=e=>{
      const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
      if(delta){e.preventDefault();center(a.x+delta[0]*.01,a.y+delta[1]*.01);}
    };
    video.onloadedmetadata=()=>jump(+frames.value);
    video.onseeked=()=>{
      if(video.seeking||Math.floor(video.currentTime*24)!==a.frame)return;
      side.ready=true;paint();
    };
    video.onerror=()=>{side.ready=false;readout.textContent="Clip unavailable";refresh();};
    video.src=ctx.media(t.file);
    return side;
  }
  function load(record){
    const iid=subject.value;
    for(const s of sides){s.video.onerror=null;s.video.onloadedmetadata=null;s.video.onseeked=null;s.video.removeAttribute("src");s.video.load();}
    if(!iid)return;
    const pair=record?.pair||linked(iid).slice(0,2).map(s=>({id:s.id}));
    const prior=saved.find(r=>r.item===iid&&valid(r)&&r.pair.every((a,k)=>a.id===pair[k].id));
    const selected=record?.note!==undefined?record:prior;
    note.value=selected?.note||"";
    sides=(selected?.pair||pair).map((a,i)=>pane(i,a));
    stage.replaceChildren(...sides.map(s=>s.el));
    tools.firstElementChild.textContent=prior?"Update comparison":"Save comparison";
    changed();
  }
  async function send(action,override){
    if(busy)return;
    const body=override||{item:subject.value,pair:sides.map(s=>({...s.data})),note:note.value};
    const token=serial;
    busy=true;refresh();result.textContent=action==="save"?"Saving…":"Comparing the two details locally…";
    try{
      const data=await post("/ads/api/match/"+action,{...stamp,...body});
      if(!root.isConnected||S.name!==p.name)return;
      if(action==="save"){
        S.frameMatch=override?null:{...body,reference:approved(body.item)};
        await ctx.reload();
      }else if(token===serial){
        result.replaceChildren(h("strong",{},"AI · "+data.verdict+" "),document.createTextNode(data.evidence),
          btn("Copy to note",{quiet:true,onclick:()=>{note.value=data.evidence.slice(0,400);}}));
      }
    }catch(e){if(token===serial)result.textContent=e.message;}
    finally{busy=false;refresh();}
  }
  function download(){
    const image=h("canvas",{width:1920,height:648}),g=image.getContext("2d");
    g.fillStyle="#11161d";g.fillRect(0,0,1920,648);
    sides.forEach(({canvas,data:a},i)=>{
      const x=i*960;
      g.drawImage(canvas,x,0);g.fillStyle="#f6ce8e";g.font="bold 26px sans-serif";
      g.fillText(p.library[subject.value].name+"   /   "+a.id+"   /   Take "+a.take,x+28,584,900);
      g.fillStyle="#dee2e7";g.font="21px sans-serif";
      g.fillText("Source frame "+(a.frame+1)+"   ·   "+clock(a.frame-spans[a.id].in_f)+" into trim   ·   "+a.zoom+"×",x+28,620);
    });
    h("a",{download:"comparison-"+sides.map(s=>s.data.id).join("-")+".png",href:image.toDataURL()}).click();
  }
  tools.append(btn("Save comparison",{main:true,onclick:()=>send("save")}),
    btn("Compare details with AI",{onclick:()=>send("compare")}),btn("Download PNG",{quiet:true,onclick:download}));
  drawShelf();
  const incoming=S.qcPair;
  S.qcPair=null;
  if(incoming && ids.includes(incoming.item) && incoming.pair.every(a=>linked(incoming.item).some(s=>s.id===a.id))){
    subject.value=incoming.item;
    const previous=saved.find(r=>r.item===incoming.item&&r.pair.every((a,k)=>a.id===incoming.pair[k].id));
    load({...incoming,note:previous?.note||""});
    return root;
  }
  if(!ids.length)return h("div",{cls:"dir-stack"},meta("Pin the same subject in Continuity on two shots with kept takes to compare them."),shelf);
  const initial=saved.find(r=>r.item===S.frameMatch?.item&&r.pair.every((a,k)=>a.id===S.frameMatch.pair[k].id)&&valid(r))||saved.find(valid);
  if(initial)subject.value=initial.item;
  load(initial);
  return root;
}
