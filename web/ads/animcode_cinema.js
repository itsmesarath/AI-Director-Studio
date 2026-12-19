import {h,btn} from "./ui.js";
import {engine} from "./animcode_engine.js";
import {compileProgram,readProgram} from "./animcode_art.js";
import {lantern} from "./animcode_lantern.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const button=(text,onclick,main=false)=>btn(text,{onclick,main});

export function cinema(ctx,io){
  let worker=null,dialog=null;
  function close(){
    worker?.stop();worker=null;dialog?.remove();dialog=null;
  }
  function show(title,body,actions){
    close();
    dialog=ctx.dialog(title,body,[button("Close",close),...actions],{stay:true});
    dialog.querySelector(".ads-dialog").classList.add("ac-cinema");
  }
  function open(){
    io.pause();
    const meta=readProgram(io.doc().code);
    const brief=h("textarea",{"aria-label":"Film brief",rows:4,maxlength:1600,
      placeholder:"A mechanical orrery in a dark observatory. Brass rings turn as a moon orbits its planet. 7 seconds, 16:9."});
    brief.value=io.brief().replace(/^pure code\s*[:,]?\s*/i,"");
    const act=rev=>{
      if(!brief.value.trim()){brief.focus();return;}
      close();io.ask((rev?"Revise this code film. ":"Pure code. ")+brief.value.trim());
    };
    const body=box("ac-program",h("p",{},"Describe what happens, how the camera moves and how long it lasts. The Director writes a new Canvas script without image inputs."),
      brief,meta?h("small",{},"Revise keeps your current script as the starting point. Write new starts with a blank canvas."):null,
      box("ac-sample",box("",h("strong",{},"Lantern Reach"),h("p",{},"Offline study · A sailing boat, reflected moonlight and procedural water.")),button("Open study",()=>review(lantern))),
      h("small",{},"After you run the script, check frames to inspect motion and request a visual review."));
    show("Pure code",body,[...(meta?[button("Revise",()=>act(true))]:[]),button("Write new",()=>act(false),true)]);
    brief.focus();
  }
  function review(r){
    io.pause();
    const original=JSON.stringify(io.doc());
    const next={inherit:r.revision,title:r.title,code:compileProgram(r),images:[],fps:r.fps,aspect:r.aspect,size:r.size,frames:r.frames};
    const body=box("ac-program",h("strong",{},r.title+" · "+r.aspect+" · "+r.fps+" fps · "+(r.frames/r.fps).toFixed(2)+" s"),
      r.revision?h("p",{},r.reply):null,h("ol",{},r.beats.map(beat=>h("li",{},beat))),h("pre",{},r.code),
      h("small",{},"Review the source before running. The new draft uses no input images. Save it before leaving the project."));
    const apply=run=>{
      if(original!==JSON.stringify(io.doc())){close();io.fail("Scene changed. Ask again.");return;}
      close();io.apply(next,run);
    };
    show(r.revision?"Review revised code":"Review pure code",body,[button("Open in editor",()=>apply(false)),button("Run preview",()=>apply(true),true)]);
  }
  function inspect(){
    io.pause();
    const doc=io.doc(),meta=readProgram(doc.code),raw=JSON.stringify(doc);
    const state=h("p",{role:"status"},"Rendering samples…"),grid=box("ac-frames");
    const vision=button("Review with AI",async()=>{
      if(raw!==JSON.stringify(io.doc())){close();io.fail("Scene changed. Check frames again.");return;}
      vision.disabled=true;
      const active=dialog;
      state.textContent="The local Director is checking the sampled frames…";
      try{
        const r=await io.vision({sheet:sheet.toDataURL("image/jpeg",.88).split(",")[1],
          goal:meta?.goal||doc.title,measurements:report});
        if(active!==dialog)return;
        state.textContent=r.reply;
        body.append(h("small",{},report));
        if(r.instruction||meta){
          const edit=h("textarea",{"aria-label":"Suggested improvement",rows:3,maxlength:1200});
          edit.value=r.instruction||"";
          edit.placeholder="Describe a change you spotted in the samples…";
          body.append(edit);
          if(meta&&!doc.images.length)body.append(button("Propose revised code",()=>{
            if(!edit.value.trim()){edit.focus();return;}
            close();io.ask("Revise the current code. "+edit.value.trim());
          },true));
          edit.scrollIntoView({block:"center"});
        }
      }catch(e){if(active===dialog){state.textContent=e.message;vision.disabled=false;}}
    },true);
    vision.disabled=true;
    const body=box("ac-program",grid,state,h("small",{},"Samples run your script in the preview worker. AI review sends only the contact sheet, brief and measurements to the configured Director."));
    const start=button("Render samples",async()=>{
      start.disabled=true;
      const job=worker=engine(io.root,doc,ctx.media);
      try{
        let last=null,flat=0,still=0,delta=0;
        for(let i=0;i<frames.length;i++){
          const frame=frames[i],bitmap=await job.render(frame);
          if(job!==worker){bitmap.close();return;}
          const c=h("canvas",{width:w,height:hgt}),g=c.getContext("2d");
          g.drawImage(bitmap,0,0,w,hgt);bitmap.close();
          const pixels=g.getImageData(0,0,w,hgt).data;
          let change=0,low=255,high=0;
          for(let p=0;p<pixels.length;p+=4){
            const l=.21*pixels[p]+.72*pixels[p+1]+.07*pixels[p+2];
            low=Math.min(low,l);high=Math.max(high,l);
            if(last)for(let k=0;k<3;k++)change+=Math.abs(pixels[p+k]-last[p+k]);
          }
          if(high-low<7)flat++;
          if(last){
            change/=3*w*hgt;
            if(change<.12)still++;
            delta+=change;
          }
          last=pixels;
          sheet.getContext("2d").drawImage(c,(i%cols)*w,Math.floor(i/cols)*hgt);
          const time=(frame/doc.fps).toFixed(2)+" s";
          grid.append(h("button",{type:"button",title:"Seek to "+time,onclick:()=>{close();io.seek(frame);}},c,h("span",{},time)));
          state.textContent="Rendered "+(i+1)+" of "+frames.length;
        }
        report=frames.length+" samples · "+flat+" near-uniform · "+still+" nearly identical pairs · mean pixel change "+(delta/Math.max(1,frames.length-1)).toFixed(2)+" / 255";
        state.textContent=report;vision.disabled=false;
      }catch(e){
        if(job===worker){
          state.textContent=e.message;
          if(meta)body.append(button("Fix with AI",()=>{close();io.ask("Fix the current code. "+e.message);}));
        }
      }finally{job.stop();if(worker===job)worker=null;}
    });
    let report="";
    const ratio=doc.aspect==="9:16"?9/16:doc.aspect==="1:1"?1:16/9;
    const count=Math.min(9,doc.frames),cols=Math.min(3,count);
    const frames=Array.from({length:count},(_,i)=>Math.round(i*(doc.frames-1)/Math.max(1,count-1)));
    const w=Math.round(360*Math.min(1,ratio)),hgt=Math.round(w/ratio);
    const sheet=h("canvas",{width:cols*w,height:Math.ceil(count/cols)*hgt});
    state.textContent="Run this scene at "+count+" points across its timeline, including the first and last frames.";
    show("Check frames",body,[start,vision]);
    if(io.playable())start.click();
  }
  return {close,open,inspect,review,study:()=>review(lantern)};
}
