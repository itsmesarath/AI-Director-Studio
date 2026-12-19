import {transitions,betweenPlan,makeBetween} from "./animcode_between.js";
import {h,btn} from "./ui.js";
import {decodeMatte} from "./animcode_matte.js";
import {posePins} from "./animcode_poses.js";

const box=(cls,...nodes)=>h("div",{cls},nodes);
const button=(text,onclick,main=false)=>btn(text,{onclick,main});
const option=(text,value)=>h("option",{value},text);
const select=(label,list)=>h("select",{"aria-label":label},list);
const field=(label,control)=>h("label",{},[h("small",{},label),control]);
const number=(label,value)=>h("input",{"aria-label":label,type:"number",value,step:.001,min:0,max:100});

export function poseEditor(ctx,io,rows,images,time,command={}){
  const arts=rows.filter(l=>l.kind==="art"&&l.actors?.length);
  const wants=a=>a.name.toLowerCase()===command.actor?.toLowerCase();
  const layer=arts.find(l=>l.actors.some(wants))||arts[0];
  if(!layer||!layer.actors.every(a=>a.cut))return io.issue("Open Characters and Separate the cast before adding poses.");
  if(command.actor&&!layer.actors.some(wants))return io.issue("Choose a character on this layer.");
  const actors=layer.actors,base=Number(layer.content);
  const statuses=h("p",{role:"status"}),canvas=h("canvas",{"aria-label":"Pose artwork"});
  const cast=select("Character",actors.map((a,i)=>option(a.name,i)));
  cast.value=String(Math.max(0,actors.findIndex(wants)));
  const list=select("Saved pose",[]),pin=select("Pose landmark",[]);
  const choice=select("Pose image",images.flatMap((im,i)=>i===base?[]:[option("["+i+"] "+im.label,i)]));
  const label=h("input",{"aria-label":"Pose name",placeholder:"e.g. Look back",maxlength:30,value:command.pose||""});
  const at=number("Pose start",Number(time.toFixed(2))),fade=number("Pose blend",0);
  const direction=h("textarea",{"aria-label":"Pose direction",maxlength:600,rows:3,
    placeholder:"She looks up. He smiles back."},command.direction||"");
  const style=h("input",{"aria-label":"Pose style",value:command.style||io.style||"original",maxlength:100});
  const seed=h("input",{"aria-label":"Pose seed",type:"number",min:0,max:4294967295,step:1,placeholder:"Random",value:command.seed??""});
  const mode=select("Pose region",[option("Full pose","full"),option("Heads only","heads")]);
  mode.value=command.mode||"full";
  if(command.generate){at.value=command.start;fade.value=command.blend;}
  const receipt=h("small",{role:"status"});
  const cues=box("ac-keyframes"),tools=box("ac-cut-tools ac-pose-options");
  let busy=false,version=0,display;
  const actor=()=>actors[Number(cast.value)];
  const selected=()=>actor().poses?.find(p=>p.name===list.value);
  const note=text=>{statuses.textContent=text;};
  const load=async i=>{
    if(!images[i])throw Error("Import a matching illustration into Images first.");
    const img=new Image();img.src=ctx.media(images[i].file);await img.decode();return img;
  };
  function paint(){
    if(!display)return;
    const {img,bits,cut}=display;
    const w=canvas.width=cut.w,h=canvas.height=cut.h;
    const g=canvas.getContext("2d");g.drawImage(img,0,0,w,h);
    const shade=g.createImageData(w,h);
    for(let i=0;i<bits.length;i++)shade.data[4*i+3]=bits[i]?0:160;
    const mask=document.createElement("canvas");mask.width=w;mask.height=h;
    mask.getContext("2d").putImageData(shade,0,0);g.drawImage(mask,0,0);
    for(const [key,[x,y]] of Object.entries(posePins(actor(),selected()))){
      g.strokeStyle="#18191e";g.lineWidth=w*.002;
      g.fillStyle=key===pin.value?"#ffd274":"#69ffe4";
      g.beginPath();g.arc(x*w/100,y*h/100,w*(key===pin.value?.009:.004),0,Math.PI*2);g.fill();g.stroke();
    }
  }
  async function preview(){
    const seq=++version,p=selected(),cut=p?.cut||actor().cut;
    display=null;pin.disabled=!p;remove.disabled=!p;
    try{
      const img=await load(p?.image??base);
      if(seq!==version||!modal.isConnected)return;
      display={img,cut,bits:decodeMatte(cut)};paint();
      note(p?"Choose a landmark and click the artwork to align it for this pose.":"Original follows the existing rig. Return to this pose with a cue.");
    }catch(e){if(seq===version)note(e.message);}
  }
  function timeline(){
    const a=actor();
    cues.replaceChildren(...(a.poseKeys||[]).map(([t,name,d])=>button(t+"% · "+name+(d?" +"+d+"%":""),()=>{
      at.value=t;fade.value=d;list.value=name;preview();
    })));
  }
  function refresh(name="Original"){
    const a=actor();
    list.replaceChildren(option("Original","Original"),...(a.poses||[]).map(p=>option(p.name,p.name)));
    list.value=name;
    pin.replaceChildren(...Object.keys(a.pins).map(k=>option(k,k)));timeline();preview();
  }
  const remove=button("Delete pose",()=>{
    const a=actor(),p=selected();if(!p)return;
    a.poses=a.poses.filter(v=>v!==p);a.poseKeys=(a.poseKeys||[]).filter(k=>k[1]!==p.name);refresh();
  });
  async function capture(generate=false){
    const name=label.value.trim();
    let index=+choice.value;
    if(!generate&&(!choice.value||!images[index]))return note("Import a second illustration using Images first.");
    if(!/^[\p{L}\p{N}_][\p{L}\p{N}_ -]{0,29}$/u.test(name)||name.toLowerCase()==="original")return note("Use a new pose name with up to 30 letters, numbers, spaces or hyphens.");
    if(actors.some(a=>(a.poses?.length||0)>=11))return note("Remove an unused pose before adding another.");
    if(actors.some(a=>a.poses?.some(p=>p.name.toLowerCase()===name.toLowerCase())))return note("Choose a new name for this pose.");
    if(generate){
      if(images.length>=12)return note("Make room in Images before generating another pose.");
      if(!direction.value.trim()||!style.value.trim()||!seed.checkValidity())return note("Check the direction, style and optional seed.");
      if(!at.value||!at.checkValidity()||!fade.value||!fade.checkValidity()||
          actors.some(a=>!schedule(a,name)))return note("Check cue limits and finish each blend before the next cue or clip end.");
    }
    busy=true;version++;tools.inert=true;canvas.inert=true;apply.disabled=cancel.disabled=true;
    note(generate?"Generating one Ideogram 4.6 pose and separating the cast…":"Separating this pose locally…");
    try{
      if(generate){
        const result=await io.api("generate_pose",{file:images[base].file,confirm:"GENERATE",
          direction:direction.value.trim(),style:style.value.trim(),mode:mode.value,seed:seed.value===""?null:+seed.value,
          actors:actors.map(({name,pins,cut})=>({name,pins,cut}))});
        if(!modal.isConnected)return;
        index=images.length;
        const caption=(name+" · Ideogram 4.6 · "+result.seed+" · "+style.value).slice(0,100);
        images.push({file:result.file,label:caption});
        choice.append(option("["+index+"] "+caption,index));choice.value=index;
        receipt.textContent=caption;
        if(!result.mattes)return note("Image added. Retry Capture pose without regenerating. "+result.warning);
        actors.forEach((a,i)=>{
          (a.poses??=[]).push({name,image:index,pins:result.pins[i],cut:result.mattes[i]});
          a.poseKeys=schedule(a,name);
        });
        receipt.textContent+=" · Cued for "+actors.length+". Check "+(result.review.join(", ")||"the landmarks")+".";
        label.value="";refresh(name);return;
      }
      const [old,next]=await Promise.all([load(base),load(index)]);
      if(Math.abs(next.width/next.height/(old.width/old.height)-1)>.02)throw Error("Match the aspect ratio of the original artwork.");
      const result=await io.api("separate",{file:images[index].file,actors:actors.map(a=>({name:a.name,pins:a.pins}))});
      if(!modal.isConnected)return;
      actors.forEach((a,i)=>(a.poses??=[]).push({name,image:index,pins:{},cut:result.mattes[i]}));
      label.value="";refresh(name);
    }catch(e){note(e.message);}
    finally{busy=false;tools.inert=false;canvas.inert=false;apply.disabled=cancel.disabled=false;}
  }
  function schedule(a,name){
    const keys=(a.poseKeys||[]).filter(row=>row[0]!==+at.value);
    if(name)keys.push([+at.value,name,+fade.value]);
    keys.sort((a,b)=>a[0]-b[0]);
    if(keys.length>24||keys.some(([t,,d],i)=>t+d>(keys[i+1]?.[0]??100)+1e-6))return null;
    return keys;
  }
  function cue(drop){
    if(!at.value||!at.checkValidity()||(!drop&&(!fade.value||!fade.checkValidity())))return note("Use percentages from 0 to 100.");
    const a=actor(),keys=schedule(a,drop?null:list.value);
    if(!keys)return note("Use up to 24 cues. End each blend before the next cue or the clip end.");
    a.poseKeys=keys;timeline();note(drop?"Cue removed.":"Cue set for "+a.name+" at "+at.value+"%.");
  }
  canvas.onclick=e=>{
    if(!selected()||!display||busy)return;
    const rect=canvas.getBoundingClientRect();
    const xy=[(e.clientX-rect.left)/rect.width,(e.clientY-rect.top)/rect.height].map(v=>Math.max(0,Math.min(100,Math.round(v*100000)/1000)));
    const pins=posePins(actor(),selected());pins[pin.value]=xy;
    if(Math.hypot(...pins.left.map((v,i)=>v-pins.right[i]))<.1)return note("Separate the two eye pins.");
    selected().pins[pin.value]=xy;paint();
  };
  cast.onchange=()=>refresh(actor().poses?.some(p=>p.name===list.value)?list.value:"Original");
  list.onchange=preview;pin.onchange=paint;
  const who=select("Inbetween cast",[option("Whole cast",""),...actors.map(a=>option(a.name,a.name))]);
  const pair=select("Inbetween transition",[]);
  const count=select("Inbetween drawings",[1,2,3,4].map(n=>option(String(n),n)));
  const spacing=select("Inbetween spacing",[1,2,3,4].map(n=>option(n===1?"1 frame":n+" frames",n)));
  const curve=select("Inbetween timing",[option("Ease in & out","smooth"),option("Linear","linear")]);
  const estimate=h("small",{role:"status"}),selectMode=select("Pose tool",[option("Automatic pose · Ideogram 4.6","pose"),option("AI Inbetweening","between")]);
  who.value=command.actor?actors.find(wants).name:"";
  count.value=command.count||2;spacing.value=command.spacing||1;curve.value=command.curve||"smooth";
  function plan(){
    return betweenPlan(actors,images,base,io.frames,{only:who.value,pair:pair.value,
      count:+count.value,spacing:+spacing.value,curve:curve.value});
  }
  function summarize(){
    try{
      const jobs=plan();
      const drawings=jobs.length*(+count.value);
      estimate.textContent=drawings+" new images · "+(images.length+drawings)+" of 12 tray slots. Original cuts stay in place.";
      generate.disabled=false;
    }catch(e){estimate.textContent=e.message;generate.disabled=true;}
  }
  function options(requested){
    const labels=[...new Set(transitions(actors,who.value).map(c=>c.label))];
    pair.replaceChildren(option("All pose cuts",""),...labels.map(x=>option(x,x)));
    if(requested&&requested.toLowerCase()!=="all poses"){
      const found=labels.find(x=>x.toLowerCase()===requested.toLowerCase());
      if(!found){
        pair.selectedIndex=-1;estimate.textContent="No matching cut. Select a transition.";generate.disabled=true;return;
      }
      pair.value=found;
    }
    summarize();
  }
  const generate=button("Generate inbetweens",async()=>{
    if(busy||pair.selectedIndex<0)return;
    busy=true;version++;tools.inert=true;canvas.inert=true;apply.disabled=cancel.disabled=true;
    try{
      const {next,tray,first}=await makeBetween(actors,images,plan(),io.api,note);
      if(!modal.isConnected)return;
      if(!io.fits(rows.map(l=>l===layer?{...l,actors:next}:l)))throw Error("Reduce the number of drawings to fit the portable scene.");
      const initial=images.length;
      for(let i=initial;i<tray.length;i++)choice.append(option("["+i+"] "+tray[i].label,i));
      images.splice(0,images.length,...tray);actors.splice(0,actors.length,...next);
      cast.value=actors.findIndex(a=>a.name===first.who);
      refresh(first.name);
      estimate.textContent=(images.length-initial)+" drawings ready. Review Saved pose for each character, then Apply to copy.";
      generate.disabled=true;
    }catch(e){note(e.message);}
    finally{busy=false;tools.inert=false;canvas.inert=false;apply.disabled=cancel.disabled=false;}
  },true);
  who.onchange=()=>options();
  for(const control of [count,spacing,pair,curve])control.onchange=()=>{if(pair.selectedIndex>=0)summarize();};
  const between=box("ac-cut-tools",field("Characters",who),field("Transition",pair),
    box("ac-pin-row",field("Drawings",count),field("Hold each",spacing)),field("Timing",curve),estimate,generate);
  const automatic=box("ac-cut-tools",h("strong",{},"Ideogram 4.6 · Automatic pose"),field("Pose name",label),direction,
    box("ac-pin-row",field("Art style",style),field("Seed",seed)),mode,
    h("small",{},"One image from the original artwork. Cues everyone at this time, replacing any cue at the same instant."),
    button("Generate pose",()=>capture(true),true),receipt);
  selectMode.value=command.between?"between":"pose";
  const controls=box("ac-pose-options");
  const manual=box("ac-cut-tools",h("strong",{},"Capture a pose for the cast"),choice,button("Capture pose",()=>capture()));
  function swap(){
    const active=selectMode.value==="between";
    controls.replaceChildren(active?between:automatic);
    manual.style.display=active?"none":"grid";
    if(active)options(command.pair);
  }
  selectMode.onchange=swap;swap();
  tools.append(field("Pose tool",selectMode),controls,
    h("strong",{},"Review & timing"),box("ac-pin-row",field("Start %",at),field("Blend %",fade)),
    field("Character",cast),field("Saved pose",list),field("Adjust landmark",pin),
    box("ac-pin-row",button("Set cue",()=>cue(false),true),button("Remove cue",()=>cue(true))),cues,
    box("ac-pin-row",button("Clear cues",()=>{actor().poseKeys=[];timeline();}),remove),
    manual);
  const apply=button("Apply to copy",()=>{if(!busy&&io.apply(rows))modal.remove();},true);
  const cancel=button("Cancel",()=>{if(!busy)modal.remove();});
  const modal=ctx.dialog("Multi-Pose Characters",box("ac-separation",box("ac-cut-view",canvas,statuses),tools),
    [cancel,apply],{stay:true});
  modal.querySelector(".ads-dialog").classList.add("ac-cut-dialog");
  refresh();
  if(command.pose&&!command.generate){choice.value=command.image;capture();}
}
