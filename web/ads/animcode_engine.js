import {cameraAt,framingWarning} from "./animcode_camera.js";
import {createCinematic} from "./animcode_gpu.js";
import {readLayers,compileLayers} from "./animcode_layers.js";
// The editor never evaluates scene code. A disposable worker in an opaque sandbox
// draws into its own canvas. The host only accepts transferred bitmaps or errors.
function sandbox(){
  window.onmessage=event=>{
    if(event.source!==parent || !event.ports[0])return;
    window.onmessage=null;
    const port=event.ports[0];
    const fail=msg=>port.postMessage({error:String(msg).slice(0,320)});
    try{
      const url=URL.createObjectURL(new Blob([event.data.script],{type:"text/javascript"}));
      const worker=new Worker(url);
      URL.revokeObjectURL(url);
      worker.onerror=e=>{e.preventDefault(); fail(e.message+(e.lineno?" · line "+Math.max(1,e.lineno-2):""));};
      worker.onmessage=({data})=>{
        if(data?.bitmap instanceof ImageBitmap)port.postMessage({bitmap:data.bitmap,warning:typeof data.warning==="string"?data.warning.slice(0,320):""},[data.bitmap]);
        else if(data?.error)fail(data.error);
        else if(data?.ready===true)port.postMessage({ready:true});
      };
      port.onmessage=({data})=>{
        if(data==="stop"){worker.terminate();port.close();}
        else worker.postMessage(data,data.images||[]);
      };
      port.postMessage({connected:true});
    }catch(e){fail(e.message);}
  };
}

function workerMain(paint,cinematic){
  let canvas,ctx,images,fps,W,H,frames,renderer;
  const clamp=x=>Math.max(0,Math.min(1,x));
  const mix=(a,b,x)=>a+(b-a)*x;
  const ease=x=>clamp(x)**2*(3-2*clamp(x));
  const key=(x,a,b,from=0,to=1)=>mix(from,to,ease((x-a)/(b-a)));
  const cover=(i,zoom=1,x=.5,y=.5,alpha=1)=>{
    const im=images[i]; if(!im)return;
    const k=Math.max(W/im.width,H/im.height)*zoom;
    ctx.save();ctx.globalAlpha=clamp(alpha);
    ctx.drawImage(im,(W-im.width*k)*x,(H-im.height*k)*y,im.width*k,im.height*k);
    ctx.restore();
  };
  const circle=(x,y,r,color)=>{ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();};
  self.onmessage=({data})=>{
    try {
      if(data.images){
        ({images,fps,W,H,frames}=data);
        canvas=new OffscreenCanvas(data.width,data.height);
        ctx=canvas.getContext("2d",{alpha:false});
        if(data.cinematic)renderer=cinematic(data.width,data.height,data.cinematic);
        self.postMessage({ready:true});
        return;
      }
      const frame=data.frame, t=frame/fps, u=frame/Math.max(1,frames-1);
      const rand=n=>{const a=Math.sin(n*12.9898+78.233)*43758.5453;return a-Math.floor(a);};
      ctx.reset();ctx.scale(canvas.width/W,canvas.height/H);
      paint({ctx,W,H,frame,frames,fps,t,u,images,cover,circle,mix,ease,key,rand,TAU:Math.PI*2,captureWing:renderer?.track,captureAnchor:renderer?.anchor});
      const bitmap=renderer?renderer.render(canvas,t,u):canvas.transferToImageBitmap();
      self.postMessage({bitmap,warning:renderer?.warning},[bitmap]);
    }catch(error){self.postMessage({error:error.message||String(error)});}
  };
}

export function dimensions(doc){
  const short=doc.size,long=short===1080?1920:1280;
  return doc.aspect==="9:16"?[short,long]:doc.aspect==="1:1"?[short,short]:[long,short];
}

export function engine(mount,doc,media,full=false){
  const [W,H]=dimensions(doc),k=full?1:Math.min(1,960/Math.max(W,H));
  const width=Math.round(W*k), height=Math.round(H*k);
  const channel=new MessageChannel(),port=channel.port1;
  let pending,closed=false;
  const iframe=document.createElement("iframe");
  iframe.setAttribute("sandbox","allow-scripts");
  iframe.hidden=true;
  iframe.srcdoc='<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\' blob:; worker-src blob:; connect-src \'none\'; base-uri \'none\'; form-action \'none\'"><script>('+sandbox.toString()+')()</script>';
  const signature="ctx,W,H,frame,frames,fps,t,u,images,cover,circle,mix,ease,key,rand,TAU";
  const camera=!!doc.cinematic?.camera?.length;
  const tracked=(camera||doc.cinematic?.subject==="tracked")&&readLayers(doc.code);
  const compiled=tracked?compileLayers(tracked,doc.cinematic.subject==="tracked",camera):doc.code;
  const gpu=doc.cinematic?"((cameraAt,framingWarning)=>("+createCinematic.toString()+"))("+cameraAt.toString()+","+framingWarning.toString()+")":"null";
  const script='"use strict";\nconst drawScene=({'+signature+(tracked?",captureWing,captureAnchor":"")+'})=>{\n'+compiled+'\n};\n('+workerMain.toString()+')(drawScene,'+gpu+');';
  function stop(){
    if(closed)return;
    closed=true;
    pending?.reject(new Error("Render stopped."));
    port.postMessage("stop");port.close();iframe.remove();
  }
  function wait(){
    return new Promise((resolve,reject)=>{
      if(closed)return reject(Error("Render stopped."));
      const timer=setTimeout(()=>{reject(Error("The scene took too long. Check your loops and run again."));stop();},8000);
      const finish=fn=>v=>{clearTimeout(timer);pending=null;fn(v);};
      pending={resolve:finish(resolve),reject:finish(reject)};
    });
  }
  port.onmessage=({data})=>{
    if(data.error)pending?.reject(Error(data.error));
    else pending?.resolve(data);
  };
  const ready=(async()=>{
    const connected=wait();
    iframe.onload=()=>{if(!closed)iframe.contentWindow.postMessage({script},"*",[channel.port2]);};
    mount.append(iframe);
    await connected;
    const images=[];
    try{
      for(const item of doc.images){
        const res=await fetch(media(item.file));
        if(!res.ok)throw Error("Missing image · "+item.label);
        const bitmap=await createImageBitmap(await res.blob());
        if(Math.max(bitmap.width,bitmap.height)>3072){
          const scale=3072/Math.max(bitmap.width,bitmap.height);
          images.push(await createImageBitmap(bitmap,{resizeWidth:Math.round(bitmap.width*scale),resizeHeight:Math.round(bitmap.height*scale)}));
          bitmap.close();
        }else images.push(bitmap);
      }
      if(closed)throw Error("Render stopped.");
      const started=wait();
      port.postMessage({images,width,height,W,H,fps:doc.fps,frames:doc.frames,cinematic:doc.cinematic},images);
      const status=await started;
      if(!status.ready)throw Error("Scene did not initialize.");
    }finally{images.forEach(x=>x.close());}
  })();
  // A fast scene switch can cancel setup before the previous paint loop awaits it.
  ready.catch(()=>{});
  return {stop,width,height,async render(frame){
    await ready;
    const next=wait();port.postMessage({frame});
    const {bitmap,warning}=await next;
    this.warning=warning;
    if(!bitmap||bitmap.width!==width||bitmap.height!==height){bitmap?.close();throw Error("Keep the canvas size unchanged.");}
    return bitmap;
  }};
}
