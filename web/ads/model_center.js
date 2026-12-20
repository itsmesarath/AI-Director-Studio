import {h,btn,field} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const info=(...parts)=>h("p",{cls:"t-meta"},parts);
const link=(url,title)=>h("a",{href:url,target:"_blank",rel:"noopener noreferrer"},title);
export const size=n=>!Number.isFinite(n)?"Size unknown":n>=1e9?(n/1e9).toFixed(2)+" GB":(n/1e6).toFixed(1)+" MB";

export function modelCenter(ctx,local,changed){
  const area=box("ads-settings mc-list");
  let timer,epoch=0;
  const call=(op,b={})=>ctx.post("/ads/api/settings/setup/"+op,b);
  const close=()=>{clearTimeout(timer);modal.remove();};
  const modal=ctx.dialog("Model Center",area,[btn("Refresh",{onclick:load}),btn("Close",{onclick:close})],{stay:true});
  modal.querySelector(".ads-dialog").classList.add("is-wide");
  const alive=id=>modal.isConnected&&id===epoch;
  async function request(op,b,paint){
    const id=++epoch;
    clearTimeout(timer);
    try{
      const data=await call(op,b);
      if(alive(id))paint(data);
    }catch(e){
      if(alive(id))area.replaceChildren(info(e.message),btn("Back to models",{onclick:load}));
    }
  }
  function status(job){
    const running=job.state==="running";
    const p=h("progress",{"aria-label":"Download progress"});
    if(job.total){p.max=job.total;p.value=job.done;}
    const summary=box("ads-prov",h("strong",{},job.title+" · "+job.state),
      running?p:null,info(job.detail),
      job.done?info(size(job.done)+(job.total?" / "+size(job.total):"")):null,
      running?info("You can close this panel. The Studio service will continue the download."):null);
    if(running){
      if(!area.querySelector("progress")){
        area.replaceChildren(summary,btn("Stop download",{onclick:()=>request("cancel",{id:job.id},r=>status(r.job))}));
      }else area.firstChild.replaceWith(summary);
      const id=epoch;
      timer=setTimeout(()=>{if(alive(id))request("status",{},r=>status(r.job));},1200);
    }else{
      area.replaceChildren(summary,btn("Back to models",{onclick:load}));
      if(job.state==="complete")changed();
    }
  }
  function confirm({card:c}){
    const access=c.gated?h("input",{type:"password",autocomplete:"off",placeholder:"hf_…","aria-label":"Hugging Face read token"}):null;
    const agree=h("input",{type:"checkbox"});
    const submit=btn(c.register?"Add local model":"Download model",{main:true,disabled:true,onclick:()=>{
      if(!agree.checked||submit.disabled)return;
      submit.disabled=true;
      const body={title:c.title,token:c.token,consent:true};
      if(access){body.access=access.value.trim();access.value="";}
      request("install",body,r=>status(r.job));
    }});
    agree.onchange=()=>{submit.disabled=!agree.checked;};
    area.replaceChildren(box("ads-prov",
      h("strong",{},c.title),info(c.register?"Already in Ollama · No download":
        (c.model?"Estimated download · ":"Download · ")+size(c.size)+(c.free?" · "+size(c.free)+" free":"")),
      info(c.destination),c.sources.map(url=>info(link(url,url))),
      c.key==="h3_image"?info("Optional image engine. Reuses the H3 video text encoder. When enabled it may be selected for new Library designs and stills. Visual development previews use Ideogram. ",
        link("https://huggingface.co/MiniMaxAI/MiniMax-H3-Image/blob/main/LICENSE","H3 Image licence")):null,
      c.files?h("details",{},h("summary",{},"Files to install · "+c.files.length),c.files.map(f=>info(f))):null,
      c.gated?[info("Accept access terms on the model page first. A read token is used for this download only. Leave blank to use HF_TOKEN if configured."),
        field("Hugging Face read token",access)]:null,
      c.model?info("Requires local chat and vision support. Compatibility is checked after installation. An incompatible package can remain in Ollama. Choosing the active model is a separate step."):null,
      !c.register&&!c.size?info("Check the model page for disk and memory requirements. The download may be tens of gigabytes."):null,
      h("label",{cls:"ads-prow"},agree,c.register?"Add this model to Studio on this computer.":
        "I agree to the model terms and authorize this download on this computer.")),
      box("ads-prow",btn("Back",{onclick:load}),submit));
    area.scrollTop=0;
  }
  function review(key,model){
    area.replaceChildren(info("Checking the package and local installation…"));
    request("review",{key,model},confirm);
  }
  function row(title,subtitle,ready,click,blocked){
    return box("mc-item",box("grow",h("strong",{},title),info(subtitle)),
      ready?h("span",{cls:"ads-pill","data-state":"approved"},"Installed"):
        blocked?null:btn("Review",{onclick:click,label:"Review "+title}));
  }
  function render({packs,job,engines,local:ai}){
    if(job.state==="running")return status(job);
    const input=h("input",{type:"text",placeholder:"model:tag",maxLength:128,spellcheck:false,"aria-label":"Ollama model tag"});
    const groups=[
      ["Film rendering",["ltx25","ideogram","pi","upscale","h3","h3_image"]],
      ["Visual continuity",["grounding","owl","sam","dino","depth","da3"]]
    ];
    const ollama=ai||local;
    if(packs.some(x=>x.key==="kokoro"))groups.push(["Sound Studio",["kokoro"]]);
    const names=["Qwen 3.5 9B","Qwen 4 35B A3B"];
    const choices=ollama.models.map((m,i)=>row(m==="inkling-2-mini:26b-a5b-iq4_NL"?"Inkling 2 Mini":names[i]||m,
      m+(i===0?" · 6.6 GB · Recommended for local reviews":i===1?" · 37 GB · Optional for planning":m==="inkling-2-mini:26b-a5b-iq4_NL"?" · 19 GB · Optional vision and planning":" · Added locally"),
      ollama.available.includes(m),()=>review("ollama",m),!ollama.reachable));
    const pi=engines.pih3;
    const ide=engines.ideogram;
    area.replaceChildren(
      info("Review one package at a time. Shared files are counted once. Installing weights leaves your active model and film unchanged."),
      ...(job.state?[info("Last task · "+job.title+" · "+job.state+" · "+job.detail)]:[]),
      box("ads-prov",h("strong",{cls:"t-section"},"Director and local AI"),
        !ollama.reachable?info(link("https://ollama.com/download/windows","Install Ollama for Windows")," or start Ollama, then refresh."):null,
        choices,
        h("details",{},h("summary",{},"Add another Ollama model"),
          info("Enter a local chat and vision tag from the ",link("https://ollama.com/library","Ollama library"),". Use an explicit tag such as :latest. New models are available for manual selection."),
          box("ads-prow",field("Model tag",input),btn("Review model",{disabled:!ollama.reachable,onclick:()=>review("ollama",input.value.trim())})))),
      ...groups.map(([title,keys],i)=>box("ads-prov",h("strong",{cls:"t-section"},title),
        i===0?info("LTX-2.5 · ", engines.clips?.ltx25?.missing?.join(", ") || (engines.clips?.ltx25?"default video workflow detected":"workflow unavailable"),
          " · Ideogram ",ide?.ready?"online":ide?.why||"unavailable",
          " · pi-H3 ",pi?.ready&&pi.qualities.length?"profiles detected":pi?.missing?.join(", ")||"missing adapter or nodes"):
          info(i===1?"Optional models for visual checks and Set Studio. Depth Anything estimates distances within an approved location.":"Speech is optional. Music, ambience and effects work without voices."),
        keys.map(k=>packs.find(x=>x.key===k)).filter(Boolean).map(x=>row(x.title,
          x.blocked||(x.present?"Files present":size(x.size)+" remaining"),x.present,()=>review(x.key),x.blocked)))));
    area.scrollTop=0;
  }
  function load(){request("list",{},render);}
  area.append(info("Checking local files and services…"));
  load();
  return modal;
}
