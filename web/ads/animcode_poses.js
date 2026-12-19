// Resolve the pose schedule from clip time only. Original is the unmodified rig.
export function poseAt(actor,percent){
  let current=null;
  for(const [at,label,fade] of actor.poseKeys||[]){
    if(at>percent)break;
    const next=label==="Original"?null:actor.poses?.find(p=>p.name===label);
    if(next===undefined)throw Error("Missing pose "+label+" for "+actor.name);
    if(fade&&percent<at+fade&&next!==current){
      const f=(percent-at)/fade,v=f*f*(3-2*f);
      if(v>0)return [[current,1-v],[next,v]];
      break;
    }
    current=next;
  }
  return [[current,1]];
}

export function posePins(actor,pose){
  const pins={...actor.pins};
  for(const [key,value] of Object.entries(pose?.pins||{}))if(pins[key])pins[key]=value;
  return pins;
}

// Move both textured skeletons toward the same intermediate joints before the
// opacity mix. Keep their source axes unchanged for sampling.
export function registerBones(pose,other,weight,actor,peer,w,h){
  const blend=(a,b)=>a.map((v,i)=>v+(b[i]-v)*weight);
  // Bind the eye line and mouth separately. A neck-to-head rotation alone
  // can leave two sets of lips during a three-quarter turn.
  function face(target,person){
    const xy=k=>[person.pins[k][0]*w/100,person.pins[k][1]*h/100];
    const l=xy("left"),r=xy("right"),span=Math.hypot(l[0]-r[0],l[1]-r[1]);
    const feature=(name,a,b)=>target.bones.push({name,a,b,A:target.body(a),B:target.body(b),
      radius:span*.59,priority:120*weight*(1-weight)});
    feature("eyes",l,r);
    if(actor.pins.mouth&&peer.pins.mouth){
      const [x,y]=xy("mouth");
      feature("lips",[x-span*.28,y],[x+span*.28,y]);
    }
  }
  if(actor&&peer){face(pose,actor);face(other,peer);}
  const byName=new Map();
  for(const bone of other.bones){
    if(!byName.has(bone.name))byName.set(bone.name,[]);
    byName.get(bone.name).push(bone);
  }
  for(const bone of pose.bones){
    const target=byName.get(bone.name)?.shift();
    if(!target)continue;
    const A=blend(bone.A,target.A),B=blend(bone.B,target.B);
    if(Math.hypot(A[0]-B[0],A[1]-B[1])>.1){bone.A=A;bone.B=B;}
  }
}

export function drawPoses(layer,image,k,contacts){
  if(!layer.actors?.some(a=>a.poses?.length))return compositeCast(layer,image,k,contacts);
  const bank=images.poseCache??=new Map(),slot=layers.indexOf(layer);
  const max=ctx.canvas.width===W?2048:960;
  if(!bank.has(slot)){
    const base=cutPlates(image,layer.actors,max);
    const canvas=()=>new OffscreenCanvas(base.clean.width,base.clean.height);
    bank.set(slot,{base,out:canvas(),buffer:canvas(),mix:canvas(),sources:new Map()});
  }
  const {base,out,buffer,mix,sources}=bank.get(slot);
  const w=out.width,h=out.height,active=new Set();
  const states=layer.actors.map(actor=>poseAt(actor,100*u));
  const order=layer.actors.map((_,i)=>i).sort((a,b)=>layer.actors[a].cut.z-layer.actors[b].cut.z);
  function pieces(alt,index){
    if(!alt)return base.pieces.filter(p=>p.index===index);
    const key=alt.image+"|"+alt.name;
    active.add(key);
    if(!sources.has(key)){
      const target=images[alt.image];
      if(!target)throw Error("Missing pose image "+alt.image);
      if(Math.abs(target.width/target.height/(image.width/image.height)-1)>.02)throw Error("Match the aspect ratio of the pose artwork.");
      const aligned=new OffscreenCanvas(w,h);
      aligned.getContext("2d").drawImage(target,0,0,w,h);
      const cast=[],ids=[];
      layer.actors.forEach((a,i)=>{
        const pose=a.poses?.find(p=>p.image===alt.image&&p.name===alt.name);
        if(!pose)return;
        ids.push(i);
        cast.push({...a,pins:posePins(a,pose),cut:{...pose.cut,z:a.cut.z,arm:a.cut.arm}});
      });
      const parts=cutPlates(aligned,cast,max).pieces;
      for(const p of parts)p.index=ids[p.index];
      sources.set(key,parts);
    }
    return sources.get(key).filter(p=>p.index===index);
  }
  const g=out.getContext("2d"),b=buffer.getContext("2d"),m=mix.getContext("2d");
  g.clearRect(0,0,w,h);g.drawImage(base.clean,0,0);
  for(const i of order){
    const actor=layer.actors[i],statesHere=states[i],points=new Map();
    m.clearRect(0,0,w,h);
    for(const [pose,weight] of statesHere){
      const solo={...actor,pins:posePins(actor,pose)};
      const actors=layer.actors.map((a,j)=>j===i?solo:{...a,pins:posePins(a,states[j].at(-1)[0])});
      const other=statesHere.length===2?statesHere.find(pair=>pair[0]!==pose):null;
      const peer=other?{...actor,pins:posePins(actor,other[0])}:null;
      const local=new Map(contacts),marks=new Map();
      local.delete(actor.name);
      b.clearRect(0,0,w,h);
      for(const piece of pieces(pose,i)){
        const sub={...layer,actors,solo,part:piece.part,peer,weight,marks};
        b.drawImage(performArt(sub,piece.image,k*image.width/w,local),0,0);
      }
      if(local.has(actor.name))marks.set("",local.get(actor.name));
      for(const [name,[x,y]] of marks){
        const prev=points.get(name)||[0,0];
        points.set(name,[prev[0]+x*weight,prev[1]+y*weight]);
      }
      if(!other)g.drawImage(buffer,0,0);
      else{
        // Morph the landmarks through the entire interval, but change the
        // painted detail near its midpoint to avoid double eyes and fingers.
        m.globalCompositeOperation="lighter";m.globalAlpha=weight**5/(weight**5+(1-weight)**5);
        m.drawImage(buffer,0,0);
      }
    }
    if(statesHere.length===2)g.drawImage(mix,0,0);
    for(const [key,[x,y]] of points){
      if(!key)contacts.set(actor.name,[x,y]);
      else if(typeof captureAnchor==="function")captureAnchor(key,x,y);
    }
  }
  for(const [key,parts] of sources)if(!active.has(key)){
    for(const part of parts)images.characterCache?.delete(part.image);
    sources.delete(key);
  }
  return out;
}

export function shiftPoseImages(rows,i,j){
  const poses=rows.flatMap(row=>(row.actors||[]).flatMap(a=>a.poses||[]));
  if(j===null&&poses.some(p=>p.image===i))return false;
  for(const pose of poses){
    if(j===null&&pose.image>i)pose.image--;
    else if(j!==null&&(pose.image===i||pose.image===j))pose.image=pose.image===i?j:i;
  }
  return true;
}

// Delta-code the mask span boundaries so a pose bank fits in a portable Scene.js.
export function packPoses(rows){
  const packed=structuredClone(rows);
  for(const row of packed)for(const a of row.actors||[])for(const p of a.poses||[]){
    const raw=atob(p.cut.runs);
    let bytes="",last=0;
    for(let i=0;i<raw.length;i+=3){
      const offset=raw.charCodeAt(i)*65536+raw.charCodeAt(i+1)*256+raw.charCodeAt(i+2);
      let n=offset-last;
      if(!Number.isInteger(n)||n<0)throw Error("Check pose mask spans.");
      while(n>=128){bytes+=String.fromCharCode((n&127)|128);n>>>=7;}
      bytes+=String.fromCharCode(n);last=offset;
    }
    p.cut={...p.cut,delta:btoa(bytes)};delete p.cut.runs;
  }
  return packed;
}

export function unpackPoses(rows){
  for(const row of rows)for(const a of row.actors||[])for(const p of a.poses||[]){
    if(!p.cut.delta)continue;
    const bytes=atob(p.cut.delta);
    let raw="",offset=0,shift=0;
    for(let i=0;i<bytes.length;i++){
      const n=bytes.charCodeAt(i);
      offset+=(n&127)<<shift;
      if(offset>p.cut.w*p.cut.h||shift>21||raw.length>25500)throw Error("Invalid pose mask.");
      if(n&128){shift+=7;continue;}
      raw+=String.fromCharCode(offset>>16,(offset>>8)&255,offset&255);shift=0;
    }
    if(shift||raw.length%6)throw Error("Incomplete pose mask.");
    p.cut.runs=btoa(raw);delete p.cut.delta;
  }
  return rows;
}

// Close small enclosed pinholes in clothing. Do not bridge the open space
// between an arm and the torso or overwrite another actor's mask.
export function closePoseHoles(owners,w,h){
  const limit=Math.max(9,Math.round(w*h*.00045));
  const seen=new Uint8Array(owners.length),queue=new Int32Array(owners.length);
  for(let i=0;i<owners.length;i++){
    if(owners[i]||seen[i])continue;
    let id=0,edge=false,end=1;
    seen[i]=1;queue[0]=i;
    for(let j=0;j<end;j++){
      const n=queue[j];
      if(n<w||n>=owners.length-w||n%w===0||n%w===w-1){edge=true;continue;}
      for(const k of [n-1,n+1,n-w,n+w]){
        if(owners[k]){
          if(id&&id!==owners[k])edge=true;
          id=owners[k];
        }else if(!seen[k]){seen[k]=1;queue[end++]=k;}
      }
    }
    if(!edge&&id&&end<=limit)for(let k=0;k<end;k++)owners[queue[k]]=id;
  }
}
