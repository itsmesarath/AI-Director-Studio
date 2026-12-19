import {h,btn} from "./ui.js";
import {compareTakes} from "./compare.js";

const row=(...kids)=>h("div",{cls:"dir-row"},kids);
const meta=text=>h("span",{cls:"t-meta"},text);
const clamp=v=>Math.min(1,Math.max(0,v));
const image=async data=>{
  const img=new Image();
  img.src="data:image/png;base64,"+data;
  await img.decode();
  return img;
};

export function repairView(ctx,switchTab){
  const {S,post}=ctx,{project:p,spans}=S.data;
  const stamp={name:p.name,created:p.created,rev:p.rev};
  const take=a=>p.shots[a.id]?.takes.find(t=>t.n===p.shots[a.id].kept);
  const pending=S.temporalRepair;
  const current=pending?.temporal.name===p.name&&pending.temporal.created===p.created;
  const records=[...(current?[pending]:[]),...(p.frame_matches||[])].filter(r=>{
    const item=p.library[r.item];
    return item&&(item.versions.find(v=>v.n===item.approved)?.sha256||null)===(r.reference||null)
      &&r.pair.every(a=>take(a)?.sha256===a.sha256&&take(a)?.n===a.take&&spans[a.id]?.in_f<=a.frame&&spans[a.id]?.out_f>a.frame);
  });
  const title=row(h("h3",{},"AI Continuity Repair"),btn("Temporal intelligence",{quiet:true,onclick:()=>switchTab("Continuity")}),
    btn("Match frames",{quiet:true,onclick:()=>switchTab("Match frames")}));
  if(!records.length)return h("div",{cls:"dir-stack"},title,meta("Save a current comparison in Match frames. A provides the reference and B receives the repair."));
  const select=h("select",{"aria-label":"Repair comparison",onchange:()=>load()},
    records.map((r,i)=>h("option",{value:i},p.library[r.item].name+" · "+r.pair.map(a=>a.id+" F "+a.frame).join(" → "))));
  const field=h("fieldset",{cls:"dir-stack rp-field"});
  const root=h("section",{cls:"dir-stack rp"},title,field);
  const last=records.findIndex(r=>r.item===S.frameMatch?.item&&r.pair.every((a,k)=>a.id===S.frameMatch.pair[k].id));
  if(last>=0&&!records[0].temporal)select.selectedIndex=last;
  function load(){
    const record=records[select.selectedIndex], [a,b]=record.pair,span=spans[b.id];
    const sh=p.shots[b.id], length=span.out_f-span.in_f, anchor=b.frame-span.in_f+1;
    const matches=sh.takes.filter(t=>{const r=t.provenance?.repair;
      return r?.item===record.item&&r.pair.every((s,i)=>["id","frame","sha256","zoom","x","y"].every(k=>s[k]===record.pair[i][k]));});
    const last=matches.at(-1)?.provenance;
    const status=h("div",{role:"status",cls:"t-meta"});
    const prompt=h("textarea",{"aria-label":"Repair instruction",rows:3,maxlength:600,
      placeholder:"Describe only what should change in B and what must remain intact."});
    prompt.value=record.prompt||last?.repair.prompt||"";
    const number=(label,min,max,value)=>h("input",{"aria-label":label,type:"number",min,max,step:1,value});
    const seed=number("Repair seed",0,2147483647,last?.repair.seed??1729);
    const first=record.temporal?record.start-span.in_f+1:1,end=record.temporal?record.stop-span.in_f:length;
    const start=number("First frame",first,anchor,first), stop=number("Last frame",anchor,end,end);
    const preview=h("div",{cls:"dir-stack"});
    const generate=btn("Generate preview",{main:true,onclick:request});
    const before=h("canvas"),reference=h("canvas");
    function still(side,canvas){
      const clip=h("video",{muted:true,preload:"auto",playsinline:true});
      clip.onloadedmetadata=()=>clip.currentTime=(side.frame+.25)/24;
      clip.onseeked=()=>{
        const w=clip.videoWidth,h=clip.videoHeight,cw=Math.round(w/side.zoom),ch=Math.round(h/side.zoom);
        const x=Math.max(0,Math.min(w-cw,Math.round(side.x*w-cw/2)));
        const y=Math.max(0,Math.min(h-ch,Math.round(side.y*h-ch/2)));
        canvas.width=cw;canvas.height=ch;
        canvas.getContext("2d").drawImage(clip,x,y,cw,ch,0,0,cw,ch);
      };
      clip.src=ctx.media(take(side).file);
    }
    still(a,reference);still(b,before);
    const clear=()=>{preview.replaceChildren();status.textContent="";};
    for(const input of [start,stop,seed,prompt])input.oninput=clear;
    async function request(){
      if(!prompt.value.trim()||[start,stop,seed].some(el=>!el.value||!el.checkValidity())){
        status.textContent="Enter an edit and a valid range containing frame "+anchor+".";return;
      }
      const body={...stamp,item:record.item,pair:record.pair,seed:+seed.value,prompt:prompt.value,temporal:record.temporal,
        start:span.in_f+(+start.value)-1,stop:span.in_f+(+stop.value)};
      clear();field.disabled=true;
      status.textContent="Tracking frame B and preparing the Ideogram 4.6 edit…";
      try{
        const data=await post("/ads/api/repair/preview",{...body,confirm:"GENERATE"});
        if(!root.isConnected)return;
        const [orig,edit]=await Promise.all([image(data.original),image(data.edit)]);
        status.textContent="Tracked "+data.count+" of "+(body.stop-body.start)+" frames · "+
          (data.first-span.in_f+1)+"–"+(data.last-span.in_f+1)+". Frames outside the track keep their original content.";
        const canvas=h("canvas",{cls:"rp-mask",width:orig.width,height:orig.height,"aria-label":"Draw a rectangular repair area"});
        const g=canvas.getContext("2d",{willReadFrequently:true});
        function pixels(img){
          g.drawImage(img,0,0,canvas.width,canvas.height);
          return g.getImageData(0,0,canvas.width,canvas.height);
        }
        const src=pixels(orig),target=pixels(edit),output=g.createImageData(canvas.width,canvas.height);
        const preset=record.mask||last?.mask;
        let box=preset?{...preset}:{left:.15,top:.15,right:.85,bottom:.85},origin=null;
        const slider=(name,max,value)=>h("input",{type:"range","aria-label":name,min:0,max,step:1,value,oninput:draw});
        const feather=slider("Feather",50,Math.round(100*(preset?.feather??.15)));
        const strength=slider("Strength",100,Math.round(100*(preset?.strength??1)));
        const label=meta("");
        function draw(){
          const {width:w,height:h}=canvas,l=box.left*w,r=box.right*w,t=box.top*h,d=box.bottom*h;
          const soft=Math.max(.001,Math.min(r-l,d-t)*feather.value/100);
          output.data.set(src.data);
          for(let y=Math.floor(t);y<d;y++)for(let x=Math.floor(l);x<r;x++){
            const f=clamp(Math.min(x+.5-l,r-x-.5,y+.5-t,d-y-.5)/soft);
            const alpha=f*f*(3-2*f)*strength.value/100;
            for(let k=4*(y*w+x);k<4*(y*w+x)+3;k++) output.data[k]=src.data[k]+alpha*(target.data[k]-src.data[k]);
          }
          g.putImageData(output,0,0);
          g.strokeStyle="#ffca78";g.lineWidth=Math.max(.5,w/500);g.strokeRect(l,t,r-l,d-t);
          label.textContent="Feather "+feather.value+"% · Strength "+strength.value+"%";
        }
        function point(e){
          const rect=canvas.getBoundingClientRect();
          return [clamp((e.clientX-rect.left)/rect.width),clamp((e.clientY-rect.top)/rect.height)];
        }
        canvas.onpointerdown=e=>{if(field.disabled)return;canvas.setPointerCapture(e.pointerId);origin=point(e);};
        canvas.onpointermove=e=>{
          if(!origin||field.disabled)return;
          const [x,y]=point(e),[u,v]=origin;
          box={left:Math.min(u,x),top:Math.min(v,y),right:Math.max(u,x),bottom:Math.max(v,y)};
          draw();
        };
        canvas.onpointerup=canvas.onpointercancel=()=>origin=null;
        const reply=h("div",{role:"status",cls:"t-meta"});
        const apply=btn("Create draft take",{main:true,onclick:async()=>{
          if(box.right-box.left<.025||box.bottom-box.top<.025||+strength.value===0){
            reply.textContent="Draw a larger patch and increase the strength.";return;
          }
          field.disabled=true;reply.textContent="Rendering the tracked patch and checking the clip…";
          try{
            const res=await post("/ads/api/repair/draft",{...body,key:data.key,...box,feather:+feather.value/100,strength:+strength.value/100});
            if(S.name===p.name){
              S.frameMatch=record;
              await ctx.reload();
              ctx.toast(res.id+" · Draft take "+res.take+" ready. Your kept take is unchanged.");
            }
          }catch(e){reply.textContent=e.message;}
          finally{field.disabled=false;}
        }});
        preview.append(h("strong",{},"Repair mask"),meta("Drag a rectangle over the detail to replace. The gold border marks the blend boundary."),
          canvas,row(btn("Full crop",{onclick:()=>{box={left:0,top:0,right:1,bottom:1};draw();}}),
          btn("Show original",{onclick:()=>g.putImageData(src,0,0)}),btn("Show repair",{onclick:draw}),label),
          row(meta("Feather"),feather,meta("Strength"),strength),row(apply,reply));
        draw();
      }catch(e){status.textContent=e.message;}
      finally{field.disabled=false;}
    }
    field.replaceChildren(row(select,meta("A is the reference. Only B receives the patch.")),
      h("div",{cls:"fm-stage"},h("div",{cls:"fm-pane"},meta("A · "+a.id+" reference"),reference),
        h("div",{cls:"fm-pane"},meta("B · "+b.id+" target · frame "+anchor),before)),
      meta(record.note),...(record.temporal?[meta("Suggested source range · F "+record.start+"–"+(record.stop-1)+". The controls below count from 1 at the trim start.")]:[]),
      h("strong",{},"Repair instruction"),prompt,
      row(meta("Seed"),seed,meta("First frame"),start,meta("Last frame"),stop,meta("of "+length)),
      meta("Best for rigid details that move across the frame. Use a short range for camera cuts, occlusions or changes in perspective."),
      row(generate,status),preview);
    if(matches.length){
      const latest=matches.at(-1);
      field.append(row(h("strong",{},b.id+" · Repair take "+latest.n),
        btn("Compare at repair",{onclick:()=>compareTakes(ctx,sh,take(b),latest,{a:b.frame,b:b.frame})}),
        btn("Review repair",{onclick:()=>{S.repairReview={id:b.id,n:latest.n};ctx.review(b.id);}})),
        h("video",{src:ctx.media(latest.file),controls:true,preload:"metadata",playsinline:true}));
    }
  }
  load();
  return root;
}
