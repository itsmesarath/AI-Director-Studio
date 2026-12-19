// The atlas contains one instance number per pixel. Zero is unclassified.
export const materials = {
  ground:["Paving","#bc91ff"], puddle:["Puddle","#3edbff"], window:["Window","#ffc062"],
  lamp:["Lamp","#fff58c"], sky:["Sky","#5b9aff"], leaves:["Foliage","#5ee8a2"],
  roof:["Roof","#ff8276"], awning:["Awning","#ff9aac"], umbrella:["Umbrella","#e991ff"]
};
export const isCover = kind => ["roof","awning","umbrella"].includes(kind);
export function suggest(items,digest) {
  const enabled=[],shelter=[];
  items.forEach(({kind,score},i)=>{
    if (score < .38) return;
    enabled.push(i+1);
    // A roof may be far behind the subject. Only suggest shelter for a distinct, confident canopy.
    if (kind!=="roof" && isCover(kind) && score>=.5) shelter.push(i+1);
  });
  return {digest,enabled,shelter};
}
export function toggleSurface(cfg,id) {
  if (cfg.enabled.includes(id)) {
    cfg.enabled=cfg.enabled.filter(v=>v!==id);
    cfg.shelter=cfg.shelter.filter(v=>v!==id);
  } else cfg.enabled.push(id);
}

// Project from the lower silhouette, following the direction of falling rain.
// This is an editable approximation and does not infer a building interior.
export function rainShadow(ids,w,h,shelter,wind,items=[]) {
  const dry=new Uint8Array(ids.length);
  for (const id of shelter) {
    const bottom=new Int32Array(w).fill(-1);
    let cutoff=0;
    const widths=new Uint16Array(h);
    if (items[id-1]?.kind==="umbrella") {
      // Narrow rows at the shaft and handle must not move the shelter to the ground.
      for (let i=0;i<ids.length;i++) if (ids[i]===id) widths[Math.floor(i/w)]++;
      cutoff=.24*Math.max(...widths);
    }
    for(let i=0;i<ids.length;i++) if (ids[i]===id && widths[Math.floor(i/w)]>=cutoff) bottom[i%w]=Math.floor(i/w);
    const span=bottom.reduce((n,y)=>n+(y>=0),0);
    const reach=Math.min(h*.24,span*.7);
    for(let x=0;x<w;x++) if(bottom[x]>=0) {
      for(let d=1;d<=reach && bottom[x]+d<h;d++) {
        const col=x+Math.round(d*wind/180);
        if (col>=0 && col<w) dry[(bottom[x]+d)*w+col]=1;
      }
    }
  }
  return dry;
}

export function surfaceAtlas(image,record,w,h) {
  const read=document.createElement("canvas");read.width=w;read.height=h;
  const c=read.getContext("2d");c.imageSmoothingEnabled=false;c.drawImage(image,0,0,w,h);
  const bytes=c.getImageData(0,0,w,h).data;
  const ids=new Uint8Array(w*h);
  for(let i=0;i<ids.length;i++) ids[i]=bytes[4*i];
  let last;
  const items=record.items;
  function layers(config,wind) {
    const key=JSON.stringify([config,wind]);
    if (last?.key===key) return last;
    const kinds=items.map((it,i)=>config.enabled.includes(i+1)?it.kind:"");
    const dry=rainShadow(ids,w,h,config.shelter,wind,items);
    const overlay=c.createImageData(w,h);
    const palette=items.map(it=>materials[it.kind][1].slice(1).match(/../g).map(v=>parseInt(v,16)));
    const water=[];
    for (let i=0;i<ids.length;i++) {
      const id=ids[i], kind=kinds[id-1];
      if (kind==="puddle" && !dry[i]) water.push(i);
      if (dry[i]) overlay.data.set([57,228,222,155],4*i);
      else if (id) {
        overlay.data.set(palette[id-1],4*i);
        overlay.data[i*4+3]=kind?152:34;
      }
    }
    c.putImageData(overlay,0,0);
    last={key,dry,water,w,h,overlay:read,kind:i=>kinds[ids[i]-1]};
    return last;
  }
  return {items,digest:record.digest,layers,
    pick:(x,y)=>ids[Math.min(h-1,Math.floor(y*h))*w+Math.min(w-1,Math.floor(x*w))]};
}

// Reflection streaks and ripple rings are clipped to their respective masks in paint().
export function wetLight(c,W,H,s) {
  for (const [light,color] of [[s.warm,"255,185,90"],[s.cool,"129,198,255"]]) {
    if (!light.power) continue;
    const x=light.x*W/100,y=light.y*H/100;
    c.save();c.translate(x,y);
    c.scale(.09*W+light.radius*.001*W,H);
    const g=c.createRadialGradient(0,.5,0,0,.5,.68);
    g.addColorStop(0,"rgba("+color+",.83)");g.addColorStop(1,"rgba("+color+",0)");
    c.fillStyle=g;c.globalAlpha=light.power*s.rain/10000;c.fillRect(-1,0,2,1);
    c.restore();
  }
}
export function ripples(c,W,H,s,t,scene) {
  const {water,w,h}=scene;
  if (!water.length) return;
  c.lineWidth=Math.min(W,H)*.0015;c.strokeStyle="#d8efff";
  const count=Math.ceil(Math.min(120,water.length/(w*h)*1150)*s.rain/100);
  for(let i=0;i<count;i++) {
    const wave=t*1.35+i*.618, age=wave%1;
    const idx=water[((i+7)*7919+Math.floor(wave)*1733)%water.length];
    const radius=(.003+.03*age)*Math.min(W,H);
    c.globalAlpha=.68*(1-age);
    c.beginPath();c.ellipse((idx%w)*W/w,Math.floor(idx/w)*H/h,radius,radius*.25,0,0,Math.PI*2);c.stroke();
  }
}
