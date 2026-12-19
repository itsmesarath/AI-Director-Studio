import {posePins} from "./animcode_poses.js";

// Only insert before hard cuts. Original actor keys, including dissolves, stay intact.
export function transitions(actors,only=""){
  const cuts=[];
  for(const a of actors){
    if(only&&only!==a.name)continue;
    let prev=[0,"Original",0];
    for(const cue of a.poseKeys||[]){
      if(cue[0]>0&&!cue[2]&&cue[1]!==prev[1]){
        cuts.push({actor:a,from:prev[1],to:cue[1],prior:prev[0]+prev[2],at:cue[0],
          label:prev[1]+" to "+cue[1]});
      }
      prev=cue;
    }
  }
  return cuts;
}

export function betweenPlan(actors,images,base,frames,{only,pair,count,spacing,curve}){
  if(!Number.isInteger(frames)||frames<2)throw Error("Choose a clip at least two frames long.");
  if(![count,spacing].every(n=>Number.isInteger(n)&&n>=1&&n<=4)||!["smooth","linear"].includes(curve))
    throw Error("Use 1–4 drawings and a spacing of 1–4 frames.");
  const cuts=transitions(actors,only).filter(c=>!pair||pair===c.label);
  if(!cuts.length)throw Error("Set a pose cue with zero blend after the first frame.");
  const end=(a,name)=>{
    const pose=name==="Original"?null:a.poses?.find(p=>p.name===name);
    if(pose===undefined)throw Error("Missing pose "+name+" for "+a.name);
    const file=images[pose?.image??base]?.file;
    if(!file)throw Error("Missing artwork for "+name);
    return {file,person:{name:a.name,pins:posePins(a,pose),cut:pose?.cut||a.cut}};
  };
  const jobs=new Map(),length=frames-1;
  const firstFrame=t=>Math.ceil(t*length/100-1e-8);
  const added=new Map(),names=new Set(actors.flatMap(a=>(a.poses||[]).map(p=>p.name.toLowerCase())));
  let index=1;
  for(const c of cuts){
    const from=end(c.actor,c.from),to=end(c.actor,c.to);
    if(from.file===to.file)throw Error("Choose two different pose images.");
    const start=firstFrame(c.at)-spacing*count;
    if(start<=firstFrame(c.prior))throw Error(c.actor.name+" · "+c.label+" needs more room. Reduce drawings or spacing.");
    const key=JSON.stringify([from.file,to.file,c.from,c.to]);
    if(!jobs.has(key)){
      const labels=Array.from({length:count},()=>{
        while(names.has("tween "+index))index++;
        const label="Tween "+index++;
        names.add(label.toLowerCase());return label;
      });
      jobs.set(key,{labels,ends:[{file:from.file,actors:[]},{file:to.file,actors:[]}],targets:[],count,curve});
    }
    const job=jobs.get(key);
    let target=job.targets.find(t=>t.name===c.actor.name);
    if(!target){
      target={name:c.actor.name,starts:[]};job.targets.push(target);
      job.ends[0].actors.push(from.person);job.ends[1].actors.push(to.person);
      const total=(added.get(c.actor)||0)+count;
      if(total+(c.actor.poses?.length||0)>11)throw Error("Use at most 11 alternate poses per character.");
      added.set(c.actor,total);
    }
    // Floor to a thousandth so rounding never delays a drawing by one frame.
    target.starts.push(job.labels.map((_,i)=>Math.floor(100000*(start+spacing*i)/length)/1000));
  }
  for(const a of actors)if((a.poseKeys?.length||0)+count*cuts.filter(c=>c.actor===a).length>24)
    throw Error("Use at most 24 pose cues per character.");
  if(images.length+jobs.size*count>12)throw Error("The Images tray holds 12 images. Reduce drawings or select a single transition.");
  return [...jobs.values()];
}

export async function makeBetween(actors,images,jobs,api,progress){
  // Stage all changes. A failed pair must never leave half a sequence on the timeline.
  const next=structuredClone(actors),tray=images.slice();
  let first;
  for(const [j,job] of jobs.entries()){
    progress("Fitting local motion · "+(j+1)+" of "+jobs.length);
    const {drawings}=await api("inbetween",{confirm:"INBETWEEN",ends:job.ends,count:job.count,curve:job.curve});
    if(drawings?.length!==job.count)throw Error("Incomplete drawing sequence.");
    drawings.forEach(({file,actors:parts},i)=>{
      const name=job.labels[i],image=tray.length;
      tray.push({file,label:name+" · AI Inbetweening"});
      job.targets.forEach(({name:who,starts},k)=>{
        const actor=next.find(a=>a.name===who),part=parts[k];
        if(!part?.cut||part.name!==who||!file)throw Error("Unexpected character order in the inbetweens.");
        first??={who,name};
        const pins=Object.fromEntries(Object.entries(part.pins).filter(([key,p])=>p.some((n,i)=>n!==actor.pins[key][i])));
        (actor.poses??=[]).push({name,image,pins,cut:part.cut});
        for(const times of starts)actor.poseKeys.push([times[i],name,0]);
        actor.poseKeys.sort((a,b)=>a[0]-b[0]);
      });
    });
  }
  return {next,tray,first};
}
