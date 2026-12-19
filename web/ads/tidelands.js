import {h,btn} from "./ui.js";

const labels={set:"Setting",subject:"Subject",light:"Light",water:"Waves",gate:"Gate",camera:"Camera",
  seed:"Set seed",azimuth:"View angle °",elevation:"Elevation °",span:"Frame width",start_y:"Path start",end_y:"Path end"};
const names={duo:"Crab + turtle",lagoon_day:"Lagoon daylight",blue_hour:"Blue hour",apricot_sunset:"Apricot sunset",
  landscape:"Scenery only",locked:"Locked off",push:"Push in",pull:"Pull back",track:"Follow",shell:"Scallop"};
const grid={display:"grid",gridTemplateColumns:"repeat(auto-fit,minmax(min(126px,100%),1fr))",gap:"10px"};
const row=(...kids)=>h("div",{cls:"dc-row"},kids);

export function tidelandsCard(ctx,stamp,r,chat){
  const scene={...r.scene}, fields={};
  const card=h("div",{cls:"dc-work"});
  const info=h("small",{role:"status"},"Preview three frames without saving any changes.");
  const output=h("div",{style:{display:"grid",gridTemplateColumns:"repeat(3,minmax(0,1fr))",gap:"4px"}});
  const actions=row();
  const post=body=>ctx.post("/ads/api/director/tidelands_run",{...stamp,id:r.shot,...body});
  let pending=false;
  function reset(){
    output.replaceChildren();
    info.textContent="Preview three frames without saving any changes.";
    actions.replaceChildren(btn("Preview frames",{main:true,onclick:()=>make(true)}));
    fields.gate.disabled=scene.set!=="sandcastle";
    if(fields.gate.disabled)fields.gate.value=scene.gate="closed";
  }
  function field(key){
    const choices=r.options[key],range=r.limits[key];
    const el=choices?h("select",{},choices.map(value=>h("option",{value},names[value]||value[0].toUpperCase()+value.slice(1)))):
      h("input",{type:"number",min:range[0],max:range[1],step:range[2],required:true});
    el.style.cssText="width:100%;min-width:0";
    el.value=scene[key];
    el.addEventListener("input",()=>{
      scene[key]=choices?el.value:el.valueAsNumber;
      reset();
    });
    fields[key]=el;
    return h("label",{style:{display:"grid",gap:"4px",minWidth:0}},h("small",{},labels[key]),el);
  }
  async function make(preview){
    if(pending||!chat.current())return;
    if(Object.values(fields).some(el=>!el.reportValidity()))return;
    pending=true;
    chat.lock(true,preview?"Drawing start, middle and end…":"Rendering "+r.frames+" frames locally…");
    for(const el of Object.values(fields))el.disabled=true;
    try{
      const data=await post({scene,op:preview?"preview":"guide",confirm:preview?undefined:"SAVE_H3_MOTION"});
      if(!chat.here())return;
      if(preview){
        output.replaceChildren(...data.images.map((image,i)=>h("img",{src:"data:image/jpeg;base64,"+image,
          alt:["Opening","Midpoint","End"][i],style:{width:"100%",borderRadius:"6px"}})));
        info.textContent="H3 will use the movement cues. The approved artwork and current cut stay unchanged.";
        actions.replaceChildren(btn("Save H3 motion guide",{main:true,onclick:()=>make(false)}));
        actions.scrollIntoView?.({block:"nearest"});
      }else{
        await chat.done(r.shot+" · H3 motion guide saved");
        review(data);
      }
    }catch(error){info.textContent=error.message;}
    finally{
      pending=false;
      for(const el of Object.values(fields))el.disabled=false;
      fields.gate.disabled=scene.set!=="sandcastle";
      if(chat.here())chat.lock(false);
    }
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
      h("div",{cls:"dc-work"},player,h("p",{},data.cue),
        h("small",{},"H3 receives these cues alongside your prompt. Timing is approximate. No 3D frames are sent.")),
      [btn("Close",{onclick:()=>dialog.remove()}),open],{stay:true});
  }
  card.append(h("div",{style:grid},Object.keys(r.options).map(field)),
    h("details",{},h("summary",{},"Framing, path and continuity"),h("div",{style:grid},Object.keys(r.limits).map(field)),
      h("small",{},"Reuse the set seed for the same rocks and sand. Match path end to the next start. Smaller frame widths move closer.")),
    output,info,actions);
  reset();
  return card;
}
