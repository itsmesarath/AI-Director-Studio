import {h,btn} from "./ui.js";
import {jointPose} from "./animcode_joints.js";
import {makeSurface,poseSurface,surfaceBones} from "./animcode_mesh.js";
import {decodeMatte} from "./animcode_matte.js";

export function meshEditor({actors,a,stage,img,panel,hint,msg,seconds,at,scrub,stamp,seek,draw,setTime}){
  const button=(label,action)=>btn(label,{onclick:action});
  const defaults={detail:2,blend:48,shape:76,fabric:0};
  const missing=!actors.every(actor=>actor.cut)?"Use Separate on this artwork first.":
    !a.pins.root||!a.pins.neck?"Place pelvis and neck pins in Skeleton first.":"";
  seek.hidden=true;
  hint.textContent="A mesh binds the visible artwork to the pose. Use Joints to animate the bones.";
  panel.append(h("strong",{},"Character mesh"));
  if(!a.mesh){
    if(missing)panel.append(h("p",{},missing));
    else panel.append(button("Enable mesh",()=>{a.mesh=defaults;draw();}));
    return;
  }
  panel.append(h("div",{cls:"ac-pin-row"},button("Reset mesh",()=>{a.mesh=defaults;draw();}),
    button("Disable mesh",()=>{delete a.mesh;draw();})));
  if(missing){msg.textContent=missing;return;}
  hint.textContent="Scrub to check the wireframe against the original outline. Apply performance to see the final textures, separate arm and facial motion.";
  seek.hidden=false;
  const {w,h:height}=a.cut,bits=decodeMatte(a.cut),rgba=new Uint8ClampedArray(w*height*4);
  const canvas=h("canvas",{width:w,height,"aria-label":"Character mesh preview"}),g=canvas.getContext("2d");
  const matte=g.createImageData(w,height);
  for(let i=0;i<bits.length;i++)rgba[i*4+3]=matte.data[i*4+3]=bits[i]*255;
  stage.append(canvas);
  let mesh;
  function paint(){
    mesh??=makeSurface(w,height,rgba,a.mesh.detail);
    const pose=jointPose(a,w,height,at/100,at*seconds/100);
    poseSurface(mesh,surfaceBones(pose,"whole"),a,"whole",at/100,at*seconds/100);
    const {faces,rest,pos}=mesh;
    g.putImageData(matte,0,0);
    g.save();g.globalCompositeOperation="source-out";
    g.fillStyle="#10182199";g.fillRect(0,0,w,height);g.restore();
    g.beginPath();
    let count=0;
    for(let i=0;i<faces.length;i+=3){
      const x=faces[i],y=faces[i+1],z=faces[i+2];
      const px=Math.floor((rest[x]+rest[y]+rest[z])/3),py=Math.floor((rest[x+1]+rest[y+1]+rest[z+1])/3);
      if(px>=w||py>=height||!bits[py*w+px])continue;
      g.moveTo(pos[x],pos[x+1]);g.lineTo(pos[y],pos[y+1]);g.lineTo(pos[z],pos[z+1]);g.closePath();
      count++;
    }
    g.strokeStyle="#65eadc99";g.lineWidth=.85*w/(img.clientWidth||660);g.stroke();
    if(a.pins.cloth){
      const [x,y]=a.pins.cloth;
      g.beginPath();g.arc(x*w/100,y*height/100,6,0,2*Math.PI);g.fillStyle="#ffc578";g.fill();
    }
    msg.textContent=a.name+" · "+count.toLocaleString()+" visible triangles";
    stamp.textContent=at+"%";
  }
  scrub.value=at;scrub.oninput=()=>{at=+scrub.value;setTime(at);paint();};scrub.onchange=null;
  for(const [key,label] of [["detail","Mesh detail"],["blend","Joint blending"],["shape","Shape retention"],["fabric","Fabric response"]]){
    const detail=key==="detail",value=h("small",{});
    const slider=h("input",{type:"range","aria-label":label,min:detail?1:0,max:detail?3:100,step:1,value:a.mesh[key]});
    const refresh=()=>{value.textContent=label+" · "+(detail?["","Coarse","Medium","Fine"][a.mesh[key]]:a.mesh[key]+"%");};
    slider.oninput=()=>{a.mesh[key]=+slider.value;if(detail)mesh=null;refresh();paint();};
    if(key==="fabric"&&!a.pins.cloth)slider.disabled=true;
    refresh();panel.append(h("label",{},value,slider));
  }
  panel.append(h("small",{},a.pins.cloth?"Gold marks the cloth pin. Fabric response adds a delayed sway around it.":"Place a cloth pin in Expression to enable fabric response."));
  paint();
}
