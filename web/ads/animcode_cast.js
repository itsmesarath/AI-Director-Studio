import {meshEditor} from "./animcode_mesh_editor.js";
import {jointPose,joints,jointDegrees} from "./animcode_joints.js";
import {h,btn} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const button=(text,onclick,main=false)=>btn(text,{onclick,main});
const option=(text,value)=>h("option",{value},text);
const pins={left:"Left eye",right:"Right eye",mouth:"Mouth",hair:"Hair",cloth:"Cloth",elbow:"Elbow",wrist:"Wrist",tip:"Fingertip",knuckle:"Knuckle",ribbon:"Ribbon"};
const bodyPins={root:"Pelvis",neck:"Neck",shoulder:"Shoulder A",elbow:"Elbow A",wrist:"Wrist A",
  shoulderb:"Shoulder B",elbowb:"Elbow B",wristb:"Wrist B",hip:"Hip A",knee:"Knee A",ankle:"Ankle A",hipb:"Hip B",kneeb:"Knee B",ankleb:"Ankle B"};
const rotations=Object.fromEntries(Object.entries(joints).map(([key,[label,max,...needs]])=>[key,[label+" °",-max,max,...needs]]));
const ends={tip:"Fingertip A",tipb:"Fingertip B",toe:"Toe A",toeb:"Toe B"};
const legs=["root","neck","hip","knee","ankle","hipb","kneeb","ankleb"];
const skeletal={lean:["Lean °",-10,10,"root","neck"],shift:["Shift %",-15,15,"root","neck"],
  rise:["Rise %",-12,12,"root","neck"],walk:["Walk strength",0,100,...legs],pace:["Cycles per minute",25,100,...legs]};
for(const which of ["","b"])for(const axis of ["x","y"]){
  const suffix=(which?"B":"A")+" · "+axis.toUpperCase()+" %";
  skeletal["arm"+which+axis]=["Wrist "+suffix,-22,22,...["shoulder","elbow","wrist"].map(k=>k+which)];
  skeletal["leg"+which+axis]=["Ankle "+suffix,-22,22,...["hip","knee","ankle"].map(k=>k+which)];
}

function overlay(stage,actor,fraction,seconds,prop){
  stage.querySelector("canvas")?.remove();
  const img=stage.querySelector("img");
  if(!ready(actor)||!img.naturalWidth)return [];
  const w=img.naturalWidth,height=img.naturalHeight,unit=Math.max(1,w/(img.clientWidth||600));
  const canvas=h("canvas",{width:w,height,"aria-label":"Skeletal preview"});
  const g=canvas.getContext("2d");
  const pose=jointPose(actor,w,height,fraction,fraction*seconds);
  g.lineCap="round";
  const limb=prop?.replace(/^(upperarm|forearm|hand)/,"arm").replace(/^(thigh|shin|foot)/,"leg");
  const highlight=prop==="chest"?"spine":limb+(/^(foot|hand)/.test(prop)?" end":"");
  let segment=0;
  for(const {a,b,A,B,name} of pose.bones){
    const focus=name===highlight&&segment++===(/^(forearm|shin)/.test(prop)?1:0);
    if(["head","crown"].includes(name))continue;
    g.lineWidth=unit*2;
    g.strokeStyle="#152131bb";g.beginPath();g.moveTo(...a);g.lineTo(...b);g.stroke();
    g.lineWidth=unit*(focus?4:2.7);
    g.strokeStyle=pose.limits.includes(name)?"#ff856d":focus?"#ffca73":"#70f3d9";
    g.beginPath();g.moveTo(...A);g.lineTo(...B);g.stroke();
    for(const v of [A,B]){
      g.beginPath();g.arc(...v,unit*3.4,0,Math.PI*2);g.fillStyle="#fff";g.fill();g.stroke();
    }
  }
  stage.append(canvas);
  return pose.limits;
}
const living={
  life:["Natural motion",0,100],brow:["Brow lift",-100,100],squint:["Eye narrowing",-100,100],
  follow:["Watch butterfly",0,100],partner:["Watch partner",0,100],
  curl:["Finger curl °",-18,18,"elbow","wrist","tip"],wind:["Wind response",0,100]
};
const hints={
  life:"Adds eye darts, breathing and head motion. Your blink keys take priority.",
  brow:"Use a positive value to lift the brows or a negative one to lower them.",
  squint:"Positive values narrow the eyes. Negative values open them.",
  follow:"Follows the first visible butterfly with the eyes. Fade out before switching focus.",
  partner:"Looks toward the nearest other actor on this image. Takes priority over the butterfly.",
  curl:"Place the knuckle at the base of the finger. If omitted, it’s estimated from the wrist and tip.",
  wind:"Hair, ribbon and clothing follow the same breeze with different delays."
};
const motion={...living,tilt:["Head tilt °",-8,8],nod:["Nod",-100,100],blink:["Blink",0,100],gazeX:["Gaze X",-100,100],
  gazeY:["Gaze Y",-100,100],smile:["Smile",-100,100,"mouth"],breath:["Breathing",0,100],hair:["Hair sway",0,100,"hair"],
  cloth:["Cloth",0,100,"cloth"],bend:["Elbow °",-14,14,"elbow","wrist","tip"],wrist:["Wrist °",-22,22,"elbow","wrist","tip"]};
const round=x=>Number(x.toFixed(3));
const field=(label,control)=>h("label",{},h("small",{},label),control);
const numeric=(label,value,min=0,max=100)=>h("input",{"aria-label":label,type:"number",min,max,step:"any",value});
const valid=e=>e.value.trim()!==""&&e.checkValidity();
const ready=a=>a.pins.left&&a.pins.right&&Math.hypot(...a.pins.left.map((v,i)=>v-a.pins.right[i]))>=.1;

export function castEditor(ctx,rows,art,src,time,apply,skeleton=false,seconds=7){
  const actors=art.actors??=[];
  let index=0,mode=skeleton?"root":"left",prop=skeleton==="joints"?"chest":skeleton?"lean":"life",at=round(time);
  const tabs=box("ac-cast-tabs"),stage=box("ac-plate"),panel=box("ac-rig-fields");
  const img=h("img",{src,alt:"Place the selected landmark on this source image",draggable:"false"});
  const msg=h("span",{role:"status",cls:"ac-rig-note"});
  const hint=h("p",{}),stamp=h("small",{}),scrub=h("input",{type:"range","aria-label":"Pose time",min:0,max:100,step:.1});
  const seek=box("ac-pin-row ac-pose-seek",scrub,stamp);
  const body=box("ac-rig",box("ac-rig-view",tabs,stage,seek,hint,msg),panel);
  const fail=text=>{msg.textContent=text;};
  const save=()=>{
    if(actors.some(a=>!ready(a)))return fail("Place both eye centers for each actor.");
    const cast=rows.flatMap(r=>r.actors||[]);
    if(new Set(cast.map(a=>a.name.toLowerCase())).size!==cast.length)return fail("Choose unique actor names.");
    if(actors.some(a=>a.mesh||a.poses?.length)&&actors.some(a=>!a.cut))return fail("Clear separation before changing the cast, then separate the whole cast again.");
    if(!actors.length)delete art.actors;
    for(const a of actors)for(const chain of [["root","neck"],["shoulder","elbow","wrist"],["shoulderb","elbowb","wristb"],["hip","knee","ankle"],["hipb","kneeb","ankleb"]]){
      for(let i=1;i<chain.length;i++){
        const l=a.pins[chain[i-1]],r=a.pins[chain[i]];
        if(l&&r&&Math.hypot(l[0]-r[0],l[1]-r[1])<.1)return fail("Separate the "+chain[i-1]+" and "+chain[i]+" pins.");
      }
    }
    modal.remove();apply(rows);
  };
  const modal=ctx.dialog("Living Characters",body,[button("Cancel",()=>modal.remove()),button("Apply performance",save,true)]);
  modal.querySelector(".ads-dialog").classList.add("ac-actor-dialog");
  function add(){
    if(actors.length>=6)return fail("Use up to six actors per image.");
    let n=1;
    while(rows.some(r=>r.actors?.some(a=>a.name==="Actor "+n)))n++;
    actors.push({name:"Actor "+n,pins:{},tracks:{breath:[[0,38]],blink:[[30,100],[79,100]]}});
    index=actors.length-1;mode="left";skeleton=false;prop="life";draw();
  }
  function draw(){
    msg.textContent="";
    tabs.replaceChildren(...actors.map((a,i)=>{
      const b=button(a.name,()=>{index=i;draw();});
      b.setAttribute("aria-pressed",String(index===i));return b;
    }),button("+ Actor",add));
    stage.replaceChildren(img);
    panel.replaceChildren();
    const a=actors[index];
    img.onclick=null;
    if(!a)return;
    const name=h("input",{"aria-label":"Actor name",value:a.name,maxlength:40,onchange:()=>{
      const next=name.value.trim();
      if(!next||rows.some(r=>r.actors?.some(b=>a!==b&&b.name.toLowerCase()===next.toLowerCase()))){
        name.value=a.name;return fail("Use a unique actor name.");
      }
      for(const row of rows)if(row.link?.name===a.name)row.link.name=next;
      a.name=next;draw();
    }});
    panel.append(box("ac-pin-row",name,button("Remove actor",()=>{
      for(const row of rows)if(row.link?.name===a.name)delete row.link;
      actors.splice(index,1);index=0;draw();
    })));
    const setTab=on=>{skeleton=on;mode=on?"root":"left";prop=on==="joints"?"chest":on?"lean":"life";draw();};
    const details=button("Expression",()=>setTab(false)),rig=button("Skeleton",()=>setTab(true));
    const rotating=skeleton==="joints";
    const angles=button("Joints",()=>setTab("joints"));
    angles.setAttribute("aria-pressed",String(rotating));
    details.setAttribute("aria-pressed",String(!skeleton));rig.setAttribute("aria-pressed",String(skeleton===true));
    const mesh=button("Mesh",()=>setTab("mesh"));
    mesh.setAttribute("aria-pressed",String(skeleton==="mesh"));
    panel.append(box("ac-pin-row ac-rig-tabs",details,rig,angles,mesh));
    if(skeleton==="mesh"){
      img.onload=null;
      meshEditor({actors,a,stage,img,panel,hint,msg,seconds,at,scrub,stamp,seek,draw,setTime:v=>{at=v;}});
      return;
    }
    const landmarks=skeleton?{...bodyPins,...ends}:pins;
    hint.textContent=rotating?"Gold marks the selected segment. Positive angles turn clockwise and carry the attached joints. Pose time follows the clip.":skeleton?"Place the pelvis and neck, then the visible joints. Keep A and B on opposite sides. The green lines preview the posed bones.":"Select a pin, then click the original image. Mark both eyes from the viewer’s left to right. Other pins are optional.";
    seek.hidden=!skeleton;
    img.onload=null;
    if(skeleton){
      const update=(preview=a)=>{
        if(!skeleton||actors[index]!==a)return;
        const blocked=overlay(stage,preview,at/100,seconds,rotating?prop:null);
        msg.textContent=!ready(a)?"Mark both eyes under Expression first.":blocked.length?"Reach limit · "+blocked.join(", "):"";
      };
      scrub.value=at;stamp.textContent=at+"%";
      scrub.oninput=()=>{at=round(+scrub.value);stamp.textContent=at+"%";update();};
      scrub.onchange=draw;
      img.onload=()=>update();
      requestAnimationFrame(()=>update());
      const walk=button("Auto walk",()=>{
        if(legs.some(k=>!a.pins[k]))return fail("Place the pelvis, neck, both hips, knees and ankles first.");
        a.tracks.walk=[[0,48]];a.tracks.pace=[[0,52]];prop="walk";draw();
      });
      const reset=button("Clear body motion",()=>{
        for(const k of Object.keys({...skeletal,...rotations}))delete a.tracks[k];
        prop="lean";draw();
      });
      if(rotating){
        const clear=button("Clear joint motion",()=>{
          for(const k of Object.keys(joints))delete a.tracks[k];
          draw();
        });
        clear.disabled=!Object.keys(joints).some(k=>a.tracks[k]);
        panel.append(box("ac-pin-row",clear));
      }else panel.append(box("ac-pin-row",walk,reset));
    }else{
    const on=Object.keys(living).some(k=>a.tracks[k]);
    const enable=button("Add natural motion",()=>{
      a.tracks.life??=[[0,58]];
      if(a.pins.hair||a.pins.ribbon||a.pins.cloth)a.tracks.wind??=[[0,42]];
      prop="life";draw();
    });
    const clear=button("Clear living tracks",()=>{
      for(const key of Object.keys(living))delete a.tracks[key];
      prop="life";draw();
    });
    clear.disabled=!on;
    panel.append(box("ac-pin-row",enable,clear));
    }
    const list=box("ac-pins");
    Object.entries(landmarks).forEach(([key,label],i)=>{
      const p=a.pins[key],b=button((p?"✓ ":"")+label,()=>{mode=key;draw();});
      b.setAttribute("aria-pressed",String(mode===key));list.append(b);
      if(p&&!rotating)stage.append(h("i",{title:label,cls:key===mode?"is-active":"",style:{left:p[0]+"%",top:p[1]+"%"}},String(i+1)));
    });
    img.onclick=e=>{
      const r=img.getBoundingClientRect();
      a.pins[mode]=[round(100*(e.clientX-r.left)/r.width),round(100*(e.clientY-r.top)/r.height)];
      mode=Object.keys(landmarks).find(k=>!a.pins[k])||mode;draw();
    };
    if(!rotating)panel.append(h("strong",{},"Landmarks"),list);
    else img.onclick=null;
    const pin=a.pins[mode];
    if(pin&&!rotating){
      const xy=pin.map((v,i)=>{
        const input=numeric("Landmark "+"XY"[i],v);
        input.onchange=()=>{if(valid(input))pin[i]=round(Number(input.value));draw();};return input;
      });
      panel.append(box("ac-pin-row",field("X %",xy[0]),field("Y %",xy[1]),button("Clear pin",()=>{
        delete a.pins[mode];
        if(["root","neck"].includes(mode))delete a.mesh;
        if(mode==="cloth"&&a.mesh)a.mesh.fabric=0;
        for(const [key,def] of Object.entries({...skeletal,...rotations}))if(def.slice(3).includes(mode))delete a.tracks[key];
        if(["elbow","wrist","tip"].includes(mode)){
          delete a.tracks.curl;
          for(const r of rows)if(r.link?.name===a.name)delete r.link;
        }
        draw();
      })));
    }
    const controls=rotating?rotations:skeleton?skeletal:motion;
    const select=h("select",{"aria-label":"Motion control"},Object.entries(controls).map(([k,[label]])=>option(label,k)));
    select.value=prop;select.onchange=()=>{prop=select.value;draw();};
    const [label,min,max,...needed]=controls[prop],keys=a.tracks[prop]||[];
    const ticks=box("ac-keyframes",keys.map(([t,v])=>{
      const b=button(t+"% · "+v,()=>{at=t;draw();});b.setAttribute("aria-pressed",String(t===at));return b;
    }));
    const current=keys.find(k=>k[0]===at),timeField=numeric("Performance time",at),value=numeric("Motion value",current?.[1]??(rotating?round(jointDegrees(keys,at)):prop==="blink"?100:prop==="pace"?52:0),min,max);
    const edit=remove=>{
      if(!valid(timeField)||(!remove&&!valid(value)))return fail("Use a time from 0 to 100 and a value from "+min+" to "+max+".");
      at=round(Number(timeField.value));
      const next=keys.filter(k=>k[0]!==at);
      if(!remove)next.push([at,round(Number(value.value))]);
      if(next.length>24)return fail("Use up to 24 keys per control.");
      if(next.length)a.tracks[prop]=next.sort((a,b)=>a[0]-b[0]);else delete a.tracks[prop];
      draw();
    };
    panel.append(h("strong",{},rotating?"Joint rotation":skeleton?"Body motion":prop in living?"Living performance":"Performance"),select);
    if(rotating)panel.append(h("small",{},"Range "+min+"° to "+max+"°. Adjust the angle to preview, then set a key."));
    else if(skeleton)panel.append(h("small",{},prop==="walk"||prop==="pace"?"Walk cycles in place. Pace sets full cycles per minute.":prop==="lean"?"Positive angles lean clockwise.":prop==="shift"||prop==="rise"?"Move right or up by a percentage of torso length.":"Offset from the rest pose in percent of limb length. X moves right, Y moves down."));
    if(hints[prop])panel.append(h("small",{},hints[prop]));
    if(prop==="partner"&&actors.length<2)panel.append(h("small",{},"Add another actor to this image to activate partner gaze."));
    if(prop==="follow"&&!rows.some(r=>r.kind==="butterfly"&&r.visible))panel.append(h("small",{},"Show a butterfly layer to activate tracking."));
    if(prop==="wind"&&!a.pins.hair&&!a.pins.ribbon&&!a.pins.cloth)panel.append(h("small",{},"Place a hair, ribbon or cloth pin to see wind motion."));
    if(rotating&&needed.every(k=>a.pins[k])){
      const slider=h("input",{type:"range",min,max,step:.001,value:value.value,"aria-label":"Preview joint angle"});
      const preview=()=>{
        if(!valid(value)||!valid(timeField))return;
        const t=+timeField.value;
        const track=[...keys.filter(k=>k[0]!==t),[t,+value.value]].sort((a,b)=>a[0]-b[0]);
        overlay(stage,{...a,tracks:{...a.tracks,[prop]:track}},t/100,seconds,prop);
        stamp.textContent=t+"%";scrub.value=t;
      };
      slider.oninput=()=>{value.value=slider.value;preview();};
      value.oninput=timeField.oninput=()=>{slider.value=value.value;preview();};
      panel.append(slider);
    }
    if(needed.some(k=>!a.pins[k]))panel.append(h("p",{},(rotating?"Place pins in Skeleton · ":"Place these pins first · ")+needed.filter(k=>!a.pins[k]).map(k=>landmarks[k]).join(", ")));
    else panel.append(ticks,box("ac-pin-row",field("Time %",timeField),field(label,value)),
      box("ac-pin-row",button("Set key",()=>edit(false)),button("Delete key",()=>edit(true))));
    if(skeleton)return;
    for(const row of rows.filter(r=>r.kind==="butterfly")){
      const link=row.link;
      const start=numeric("Contact start",link?.start??40),end=numeric("Contact end",link?.end??60);
      panel.append(h("strong",{},row.name+" · "+(link?.name||"Free flight")),
        box("ac-pin-row",field("From %",start),field("Until %",end)),box("ac-pin-row",button("Perch on finger",()=>{
          if(!a.pins.tip||!a.pins.wrist||!a.pins.elbow)return fail("Place the elbow, wrist and fingertip first.");
          if(!valid(start)||!valid(end)||+start.value>=+end.value)return fail("Choose a start before the end.");
          row.link={name:a.name,start:+start.value,end:+end.value};draw();
        }),button("Release",()=>{delete row.link;draw();})));
    }
  }
  if(actors.length)draw();else add();
}
