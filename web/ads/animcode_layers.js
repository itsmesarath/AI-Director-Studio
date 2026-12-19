import {closePoseHoles,packPoses,unpackPoses,poseAt,posePins,registerBones,drawPoses} from "./animcode_poses.js";
import {makeSurface,poseSurface,paintSurface,surfaceBones,meshSkin} from "./animcode_mesh.js";
import {trimArm,decodeMatte,cutPlates,compositeCast,blendCut} from "./animcode_matte.js";
import {jointPose,joints,jointDegrees} from "./animcode_joints.js";
import {solveChain,bodyPose,skinBody} from "./animcode_skeleton.js";
import {fingerPose,livingPose,livingSource} from "./animcode_living.js";
import {performArt,land} from "./animcode_character.js";
import {examples} from "./animcode_scenes.js";

// Compile only local drawing functions. The model supplies numbers and strings as JSON.
function drawLayers(){
  const S=Math.min(W,H);
  const position=(keys,p)=>{
    const i=keys.findIndex(k=>k[0]>=p);
    if(i<0)return keys.at(-1);
    if(i===0)return keys[0];
    const a=keys[i-1],b=keys[i];
    const r=(p-a[0])/(b[0]-a[0]);
    return a.map((v,j)=>mix(v,b[j],ease(r)));
  };
  for(let index=0;index<layers.length;index++){
    const layer=layers[index];
    if(!layer.visible)continue;
    const [,x,y,size,angle,alpha]=position(layer.keys,u*100);
    if(!size||!alpha)continue;
    const color=layer.color,power=layer.amount/100;
    const seed=i=>rand(i+index*4000);
    ctx.save();
    ctx.globalAlpha=alpha/100;
    ctx.translate(W*x/100,H*y/100);
    ctx.rotate(angle*Math.PI/180);
    ctx.scale(size/100,size/100);
    ctx.translate(-W/2,-H/2);
    if(layer.kind==="art"||layer.kind==="image"){
      const im=images[Number(layer.content)];
      if(!im)throw Error(layer.name+" needs image ["+layer.content+"]");
      const k=layer.kind==="art"?Math.max(W/im.width,H/im.height):Math.min(W/im.width,H/im.height)*.48;
      ctx.drawImage(im,(W-im.width*k)/2,(H-im.height*k)/2,im.width*k,im.height*k);
    }else if(layer.kind==="solid"){
      ctx.fillStyle=color;ctx.fillRect(0,0,W,H);
    }else if(layer.kind==="text"){
      ctx.textAlign="center";ctx.textBaseline="middle";
      ctx.font="italic "+S*.075+"px Georgia";
      ctx.fillStyle=color;ctx.fillText(layer.content,W/2,H/2,W*.94);
    }else if(layer.kind==="path"){
      ctx.translate(W/2,H/2);ctx.scale(S/400,S/400);ctx.translate(-50,-50);
      ctx.fillStyle=color;ctx.fill(new Path2D(layer.content));
    }else if(layer.kind==="rain"){
      for(let j=0;j<Math.round(1040*power);j++){
        const d=seed(j+421),speed=1.1+1.3*d;
        const v=(seed(j+196)+t*speed)%1;
        const xx=(seed(j)*1.24-.15*v-.035)*W;
        const yy=(v*1.14-.09)*H;
        // A sheltered centre with faster streaks on the near edges.
        const edge=Math.min(1,Math.pow(Math.abs(xx/W-.49)*2.65,4)+.09);
        ctx.globalAlpha=alpha/100*edge*(.1+.44*d);
        ctx.lineWidth=S*(.00045+.00145*d*d);
        ctx.strokeStyle=color;
        ctx.beginPath();ctx.moveTo(xx,yy);ctx.lineTo(xx-S*.009*speed,yy+S*.047*speed);ctx.stroke();
      }
    }else if(layer.kind==="light"){
      ctx.globalCompositeOperation="screen";
      const beam=ctx.createRadialGradient(W*.12,0,0,W*.12,0,S*.94);
      beam.addColorStop(0,color);beam.addColorStop(1,color+"00");
      ctx.fillStyle=beam;
      ctx.globalAlpha=alpha/100*power*(.48+.11*Math.cos(1.7*t));
      ctx.fillRect(0,0,W,H);
      for(let i=0;i<16;i++){
        const a=seed(i)*.45*W+S*.025*Math.sin(t*.8+i);
        const b=S*(.02+.18*seed(i+50));
        ctx.globalAlpha=alpha/100*power*(.065+.05*Math.sin(t+i));
        ctx.beginPath();ctx.moveTo(a-b,0);ctx.lineTo(a,0);
        ctx.lineTo(a+S*.54,H);ctx.lineTo(a+S*.39-b,H);ctx.fill();
      }
    }else if(layer.kind==="dust"||layer.kind==="petals"){
      const petal=layer.kind==="petals";
      for(let j=0;j<(petal?52:180)*power;j++){
        const z=seed(j+13),v=(seed(j+98)+t*(.035+.08*z))%1;
        const xx=((seed(j)+t*.03+.06*Math.sin(j+v*5))%1)*W;
        ctx.save();ctx.translate(xx,((petal?v:1-v)*1.1-.05)*H);
        ctx.globalAlpha*=Math.sin(v*Math.PI)*(.45+.35*Math.sin(j+t*2));
        if(petal){
          ctx.rotate(j+t*(1+z));ctx.scale(S*.01*(1+z),S*.007*Math.cos(t*2+j));
          ctx.fillStyle=color;ctx.fill(new Path2D("M-1 0 Q0 -1.6 1 0 Q0 1.1 -1 0Z"));
        }else{
          ctx.shadowColor=color;ctx.shadowBlur=9;
          circle(0,0,S*(.0008+.004*z*z),color);
        }
        ctx.restore();
      }
    }else if(layer.kind==="butterfly"){
      const beat=Math.sin(t*TAU*(3+power*4)+.6*Math.sin(t*3));
      ctx.translate(W*.5+S*.011*Math.sin(t*5),H*.5+S*(.012*Math.cos(t*5.8)+.002*beat));
      ctx.rotate(.18*Math.sin(t*4.5));
      ctx.scale(S/900,S/900);
      const glow=ctx.createRadialGradient(0,0,2,0,0,82);
      glow.addColorStop(0,color+"75");glow.addColorStop(1,color+"00");
      circle(0,0,82,glow);
      const wing=new Path2D("M1 1 C4 -14 29 -41 44 -36 Q46 -19 27 -3 Q39 4 25 19 Q14 31 1 6Z");
      for(const side of [-1,1]){
        ctx.save();
        ctx.scale(side*(.15+.82*(.5+.5*beat)),1);
        ctx.transform(1,.17*beat,0,1,0,0);
        ctx.fillStyle="#442331";ctx.fill(wing);
        ctx.scale(.86,.85);
        const silk=ctx.createLinearGradient(0,-29,21,19);
        silk.addColorStop(0,"#fff4c0");silk.addColorStop(.4,color);silk.addColorStop(1,"#e66730");
        ctx.fillStyle=silk;ctx.fill(wing);
        ctx.strokeStyle="#81402d";ctx.lineWidth=1.5;
        ctx.stroke(new Path2D("M2 2 Q12 -10 39 -28 M3 2 L27 -4 M3 3 Q19 6 22 21 M8 -4 L20 -23"));
        for(let i=0;i<4;i++)circle(45-i*3.1,-33+i*7,1.8,"#fff3d4");
        ctx.restore();
      }
      ctx.fillStyle="#271927";ctx.beginPath();ctx.ellipse(0,1,2.4,13,0,0,TAU);ctx.fill();
      ctx.strokeStyle="#331f32";ctx.lineWidth=1.1;
      ctx.stroke(new Path2D("M0 -9 Q0 -17 7 -21 M0 -9 Q0 -17 -7 -21"));
    }else if(layer.kind==="coast")drawCoast();
    else if(layer.kind==="orbit")drawOrbit();
    else if(layer.kind==="montage")drawMontage();
    ctx.restore();
  }
}

const header="// AnimCode Director · keyframes [time %, x %, y %, size %, angle, opacity %]";
export function compileLayers(layers,track=false,camera=false,legacyCut=false){
  const multi=layers.some(l=>l.actors?.some(a=>a.poses?.length));
  const kinds=new Set(layers.map(l=>l.kind));
  const parts=[header,"const layers = "+JSON.stringify(multi?packPoses(layers):layers)+";"];
  if(multi)parts.push(unpackPoses.toString(),"unpackPoses(layers);");
  for(const [kind,name,index] of [["coast","Coast",0],["orbit","Orbit",3],["montage","Montage",1]]){
    if(kinds.has(kind))parts.push("function draw"+name+"(){\n"+examples[index].code+"\n}");
  }
  // Keep the original compiler byte-for-byte compatible with saved, unrigged scenes.
  let draw=drawLayers.toString();
  if(layers.some(l=>l.actors?.length||l.link)){
    let perform=performArt.toString();
    const meshed=layers.some(l=>l.actors?.some(a=>a.mesh));
    const articulated=multi||meshed||layers.some(l=>l.actors?.some(a=>Object.keys(a.tracks||{}).some(key=>Object.hasOwn(joints,key))));
    const living=layers.some(l=>l.actors?.some(a=>["life","brow","squint","follow","partner","wind","curl"].some(k=>a.tracks?.[k])));
    if(living){
      let life=livingPose.toString();
      if(articulated)life=life.replace("const origin=project([X,Y]);","const origin=project(jointPose(actor,w,h,u,t).body([X,Y]));")
        .replace("targets.set(owner.name,project(rotate(rotate(end,pins.wrist,value(\"wrist\")*rad),pins.elbow,value(\"bend\")*rad)));",
          `const point=rotate(rotate(end,pins.wrist,value("wrist")*rad),pins.elbow,value("bend")*rad);
        const map=jointPose(owner,w,h,u,t).hands.arm;
        targets.set(owner.name,project(map?map(point):point));`)
        .replace("project([(left[0]+right[0])*w/200,(left[1]+right[1])*h/200])","project(jointPose(other,w,h,u,t).body([(left[0]+right[0])*w/200,(left[1]+right[1])*h/200]))");
      parts.push(fingerPose.toString(),life);
      perform=livingSource(perform);
    }
    // Insert tracking only into the runtime copy. Saved scene text stays compatible.
    if(camera)perform=perform.replace("if(elbow&&wrist&&tip){",`{
      const [ex,ey]=rotate([X,Y],[px,py],angle);
      const m=ctx.getTransform(),ox=W/2+(ex/w-.5)*image.width*k,oy=H/2+((ey+shiftY)/h-.5)*image.height*k;
      captureAnchor("face "+actor.name,(ox*m.a+oy*m.c+m.e)/ctx.canvas.width,(ox*m.b+oy*m.d+m.f)/ctx.canvas.height);
    }
    if(elbow&&wrist&&tip){`).replace("const len=Math.hypot(wrist",`
      const handPoint=contacts.get(actor.name);
      captureAnchor("hand "+actor.name,handPoint[0]/W,handPoint[1]/H);
      const len=Math.hypot(wrist`);
    const skeletal=layers.some(l=>l.actors?.some(a=>Object.keys(a.tracks||{}).some(k=>/^(?:lean|shift|rise|walk|pace|(?:arm|leg)b?[xy])$/.test(k))));
    const cut=layers.some(l=>l.actors?.some(a=>a.cut));
    if(cut){
      let plateSource=cutPlates.toString();
      if(articulated)plateSource=plateSource
        .replace("hand*.78","hand*.90")
        .replace("body.arc(...e,hand*.24,0,Math.PI*2);",`const base=actor.pins.shoulder?xy(actor.pins.shoulder):e;
      const angle=Math.atan2(base[1]-e[1],base[0]-e[0]);
      body.ellipse(e[0]+Math.cos(angle)*hand*.19,e[1]+Math.sin(angle)*hand*.19,hand*.47,hand*.245,angle,0,Math.PI*2);`);
      if(meshed)plateSource=plateSource.replace("hand*.47,hand*.245","hand*(actor.mesh ? .54 : .47),hand*(actor.mesh ? .415 : .245)");
      if(multi)plateSource=plateSource.replace("let holes=owners.slice();","closePoseHoles(owners,w,h);let holes=owners.slice();");
      if(legacyCut)plateSource=plateSource.replace("      trimArm(pen,e,c,f);\n","");
      else parts.push(articulated?trimArm.toString().replace("hand*.32","hand*.41"):trimArm.toString());
      // Only used to recognize the first saved mask format. Render with the
      // stable layer slot because scene code instantiates new rows each frame.
      const composite=legacyCut?compositeCast.toString().replace("  const slot=layers.indexOf(layer);\n","").replaceAll("slot","layer"):compositeCast.toString();
      parts.push(blendCut.toString(),decodeMatte.toString(),plateSource,composite);
      perform=perform.replace(/for\(let i=0;i<4;i\+\+\)\{\s*dst\[at\+i\]=[^}]+\}/,"blendCut(src,dst,at,n,m,rx,ry);")
        .replace("const points=Object.fromEntries", "if(layer.solo&&actor!==layer.solo)continue;const points=Object.fromEntries")
        .replace("for(let y=y0;",'if(layer.part!=="arm")for(let y=y0;')
        .replace("if(blink>.005)",'if(layer.part!=="arm"&&blink>.005)')
        .replace("if(elbow&&wrist&&tip){",'if(layer.part!=="torso"&&elbow&&wrist&&tip){');
    }
    if(skeletal||articulated){
      let skin=skinBody.toString();
      if(cut)skin=skin.replace(/for\(let c=0;c<4;c\+\+\)dst\[out\+c\]=[^;]+;/,"blendCut(src,dst,out,idx,below,fx,fy);")
        .replace("const pose=bodyPose","if(layer.solo&&actor!==layer.solo)continue;const pose=bodyPose")
        .replace("bones.push(...pose.bones);",meshed?"bones.push(...surfaceBones(pose,layer.part));":articulated?`const upper=pose.bones.find(b=>b.name==="arm");
        for(const b of pose.bones){
          const forearm=(b.name==="arm"&&b!==upper)||b.name==="arm end";
          if(layer.part==="torso"&&forearm||layer.part==="arm"&&!forearm)continue;
          if(layer.part==="torso"&&b===upper)b.priority=3;
          bones.push(b);
        }`:`bones.push(...pose.bones.filter(b=>{
          const arm=b.name==="arm"||b.name==="arm end";
          return layer.part==="torso"?!arm:layer.part==="arm"?arm:true;
        }));`)
        .replace("const hand=contacts.get(actor.name);",'const hand=layer.part==="torso"?null:contacts.get(actor.name);')
        .replace("if(eye){",'if(eye&&layer.part!=="arm"){');
      if(articulated){
        parts.push(jointDegrees.toString(),jointPose.toString());
        skin=skin.replace("const pose=bodyPose(","const pose=jointPose(");
      }
      if(meshed){
        parts.push(makeSurface.toString(),surfaceBones.toString(),poseSurface.toString(),paintSurface.toString(),meshSkin.toString());
        skin=skin.replace("if(!bones.length)return plate;","if(!bones.length)return plate;\n  if(layer.solo?.mesh)return meshSkin(plate,image,bones,layer);");
      }
      if(multi){
        parts.push(closePoseHoles.toString(),poseAt.toString(),posePins.toString(),registerBones.toString(),drawPoses.toString());
        skin=skin.replace("const pose=jointPose(actor,w,h,u,t);",
          "const pose=jointPose(actor,w,h,u,t);if(layer.peer)registerBones(pose,jointPose(layer.peer,w,h,u,t),1-layer.weight,actor,layer.peer,w,h);")
          .replaceAll("captureAnchor(","record(")
          .replace("const toPlate=", "const record=(name,x,y)=>layer.marks?layer.marks.set(name,[x,y]):captureAnchor(name,x,y);const toPlate=");
      }
      parts.push(solveChain.toString(),bodyPose.toString(),skin);
      if(camera)perform=perform.replace("const high=", "const markers=new Map(),mark=(name,x,y)=>markers.set(name,[x,y]);const high=")
        .replaceAll("captureAnchor(","mark(");
      perform=perform.replace("return plate;","return skinBody(plate,image,k,layer,contacts,"+(camera?"markers":"null")+");");
    }
    parts.push(perform,land.toString(),"const contacts=new Map();");
    draw=draw.replace("ctx.drawImage(im,", "ctx.drawImage(layer.actors?.length?performArt(layer,im,k,contacts):im,")
      .replace("ctx.translate(W*.5+S*.011*Math.sin(t*5),H*.5+S*(.012*Math.cos(t*5.8)+.002*beat));",
        "const [tx,ty,air]=land(layer,contacts,x,y,size,beat);ctx.setTransform(ctx.canvas.width/W,0,0,ctx.canvas.height/H,0,0);ctx.translate(tx+S*.011*air*Math.sin(t*5),ty+S*air*(.012*Math.cos(t*5.8)+.002*beat));ctx.rotate(angle*air*Math.PI/180);ctx.scale(size/100,size/100);");
  }
  if(layers.some(l=>l.actors?.some(a=>a.cut)))draw=draw.replace("performArt(layer,im",multi?"drawPoses(layer,im":"compositeCast(layer,im");
  if(track){
    const air=draw.includes("[tx,ty,air]=land")?"air":"1";
    draw=draw.replace("const glow=ctx.createRadialGradient(0,0,2,0,0,82);",
      "captureWing(ctx.getTransform(),beat,"+air+",ctx.globalAlpha);ctx.restore();continue;");
  }else if(camera){
    draw=draw.replace("const glow=ctx.createRadialGradient(0,0,2,0,0,82);",
      "captureAnchor('butterfly',ctx.getTransform().e/ctx.canvas.width,ctx.getTransform().f/ctx.canvas.height);$&");
  }
  parts.push(draw,"drawLayers();");
  return parts.join("\n");
}
export function readLayers(code){
  if(!code.startsWith(header+"\nconst layers = "))return null;
  try{
    const rows=unpackPoses(JSON.parse(code.split("\n")[1].slice(15,-1)));
    if(Array.isArray(rows)&&rows.length<=16&&(compileLayers(rows)===code||compileLayers(rows,false,false,true)===code))return rows;
  }catch{}
  return null;
}
