// Shared by the editor and isolated render worker. No history is needed for a seek.
export function cameraAt(keys,time,anchors=new Map()){
  const hold={x:50,y:50,zoom:100,blur:0,target:"frame"};
  if(!keys?.length)return {...hold,aim:[.5,.5]};
  const i=keys.findIndex(k=>k.time>=time);
  const a=i<0?keys.at(-1):keys[Math.max(0,i-1)], b=i<0?a:keys[i];
  const p=a===b?0:(time-a.time)/(b.time-a.time),v=p*p*(3-2*p);
  const mix=(l,r)=>l+(r-l)*v;
  const zoom=mix(a.zoom,b.zoom),bound=5000/zoom;
  const center=n=>Math.min(100-bound,Math.max(bound,n));
  const x=center(mix(a.x,b.x)),y=center(mix(a.y,b.y));
  const aim=k=>anchors.get(k.target)||[x/100,y/100];
  const [x0,y0]=aim(a),[x1,y1]=aim(b);
  return {x,y,zoom,blur:mix(a.blur,b.blur),target:v<.5?a.target:b.target,aim:[mix(x0,x1),mix(y0,y1)]};
}
export function cameraKeys(keys){
  if(!Array.isArray(keys)||keys.length>16)throw Error("Use up to 16 camera keys.");
  const times=new Set();
  return keys.map(k=>{
    if(!k||Object.keys(k).length!==6||!["time","x","y","zoom","blur"].every(p=>
      Number.isFinite(k[p])&&k[p]>=(p==="zoom"?100:0)&&k[p]<=(p==="zoom"?250:100))||
      typeof k.target!=="string"||!/^(frame|butterfly|(?:face|hand) [^\r\n]{1,40})$/.test(k.target))
      throw Error("Invalid camera key.");
    const time=Number(k.time.toFixed(3));
    if(times.has(time))throw Error("Camera keys must have distinct times.");
    times.add(time);
    return {...k,time};
  }).sort((a,b)=>a.time-b.time);
}

// Screen-space margin around each actor's animated eye midpoint.
export function framingWarning(lens,anchors){
  const flags=[];
  for(const [name,[x,y]] of anchors){
    if(!name.startsWith("face "))continue;
    const edge=.5-Math.max(Math.abs(x-lens.x/100),Math.abs(y-lens.y/100))*lens.zoom/100;
    if(edge<.07)flags.push(name.slice(5)+(edge<0?" · eyes outside frame":" · eyes near edge"));
  }
  return flags.join("  /  ");
}
