// Portable row-major spans, generated once by local SAM. The canvas worker
// reconstructs the layers on first use and needs no model during playback.
export function decodeMatte(cut){
  const {w,h,runs}=cut;
  if(![w,h].every(n=>Number.isInteger(n)&&n>=1&&n<=1280)||typeof runs!=="string"||
     !runs.length||runs.length%8||runs.length>34000)throw Error("Check the saved character mask.");
  const text=atob(runs),bits=new Uint8Array(w*h);
  const number=i=>text.charCodeAt(i)*65536+text.charCodeAt(i+1)*256+text.charCodeAt(i+2);
  let stop=0;
  for(let i=0;i<text.length;i+=6){
    const from=number(i),end=number(i+3);
    if(from<stop||from>=end||end>bits.length)throw Error("Invalid mask boundaries.");
    bits.fill(1,from,end);stop=end;
  }
  return bits;
}

export function cutPlates(image,cast,maxSize){
  const scale=Math.min(1,maxSize/Math.max(image.width,image.height));
  const w=Math.round(image.width*scale),h=Math.round(image.height*scale),n=w*h;
  const canvas=()=>new OffscreenCanvas(w,h);
  const source=canvas().getContext("2d",{willReadFrequently:true});
  source.drawImage(image,0,0,w,h);
  const original=source.getImageData(0,0,w,h),pixels=new Uint32Array(original.data.buffer);
  const sorted=cast.map((actor,index)=>({actor,index})).sort((a,b)=>a.actor.cut.z-b.actor.cut.z);
  const owners=new Uint8Array(n);
  for(const [j,{actor}] of sorted.entries()){
    const cut=actor.cut,bits=decodeMatte(cut);
    for(let y=0;y<h;y++){
      const row=Math.floor((y+.5)*cut.h/h)*cut.w;
      for(let x=0;x<w;x++)if(bits[row+Math.floor((x+.5)*cut.w/w)])owners[y*w+x]=j+1;
    }
  }
  // Diffuse known neighbors inward, ignoring a small boundary where colors
  // are mixed. Propagate only into holes. Unmasked artwork remains untouched.
  function extend(labels,id,depth,allow){
    const rgba=new ImageData(w,h),data=new Uint32Array(rgba.data.buffer);
    const dist=new Int16Array(n),queue=new Int32Array(n);
    let read=0,end=0;
    for(let i=0;i<n;i++)if(labels[i]===id){
      data[i]=pixels[i];dist[i]=1;
      if((i%w&&labels[i-1]!==id)||(i%w<w-1&&labels[i+1]!==id)||
         (i>=w&&labels[i-w]!==id)||(i<n-w&&labels[i+w]!==id))queue[end++]=i;
    }
    const push=(i,d)=>{
      if(dist[i])return;
      dist[i]=d;queue[end++]=i;
    };
    while(read<end){
      const i=queue[read++],d=dist[i],x=i%w;
      if(d>1){
        let count=0,r=0,g=0,b=0;
        for(let v=-1;v<=1;v++)for(let u=-1;u<=1;u++){
          const j=i+v*w+u;
          if(x+u<0||x+u>=w||!dist[j]||dist[j]>=d)continue;
          count++;r+=rgba.data[4*j];g+=rgba.data[4*j+1];b+=rgba.data[4*j+2];
        }
        rgba.data[i*4]=r/count;rgba.data[i*4+1]=g/count;rgba.data[i*4+2]=b/count;rgba.data[i*4+3]=255;
      }
      if(d>depth)continue;
      if(x)push(i-1,d+1);
      if(x<w-1)push(i+1,d+1);
      if(i>=w)push(i-w,d+1);
      if(i<n-w)push(i+w,d+1);
    }
    if(allow)for(let i=0;i<n;i++)if(dist[i]>1&&!allow(i))data[i]=0;
    const out=canvas();out.getContext("2d").putImageData(rgba,0,0);return out;
  }
  // Exclude the silhouette's contaminated outer edge when seeding the fill.
  let holes=owners.slice();
  for(let pass=0;pass<Math.ceil(Math.max(w,h)/225);pass++){
    const prev=holes;holes=prev.slice();
    for(let i=0;i<n;i++)if(!prev[i]&&(prev[i-w]||prev[i+w]||(i%w&&prev[i-1])||(i%w<w-1&&prev[i+1])))holes[i]=1;
  }
  const clean=extend(holes,0,w+h);
  const bg=clean.getContext("2d");
  // Soften filled regions without filtering the original background.
  const blur=canvas(),g=blur.getContext("2d");
  g.filter="blur("+Math.max(1,w/260)+"px)";g.drawImage(clean,0,0);
  const cover=g.getImageData(0,0,w,h);
  for(let i=0;i<n;i++)if(!owners[i])cover.data[i*4+3]=0;
  g.putImageData(cover,0,0);bg.drawImage(blur,0,0);
  const pieces=[];
  for(const [j,{actor,index}] of sorted.entries()){
    const id=j+1,range=Math.ceil(Math.max(w,h)*.044);
    const full=extend(owners,id,range,i=>owners[i]>id);
    const {elbow,wrist,tip}=actor.pins;
    if(actor.cut.arm&&elbow&&wrist&&tip){
      const part=canvas(),pen=part.getContext("2d");
      const xy=p=>[p[0]*w/100,p[1]*h/100];
      const e=xy(elbow),c=xy(wrist),f=xy(tip);
      const hand=Math.hypot(f[0]-c[0],f[1]-c[1]);
      pen.lineCap="round";pen.strokeStyle="white";pen.lineWidth=hand*.78;
      pen.beginPath();pen.moveTo(...e);pen.lineTo(...c);pen.stroke();
      pen.lineWidth=hand*1.35;pen.beginPath();pen.moveTo(...c);pen.lineTo(...f);pen.stroke();
      pen.globalCompositeOperation="source-in";pen.drawImage(full,0,0);
      trimArm(pen,e,c,f);
      const body=full.getContext("2d");
      body.globalCompositeOperation="destination-out";body.drawImage(part,0,0);
      body.globalCompositeOperation="source-over";
      // Keep a small overlap at the elbow to cover the hinge during rotation.
      body.save();body.beginPath();body.arc(...e,hand*.24,0,Math.PI*2);body.clip();body.drawImage(part,0,0);body.restore();
      pieces.push({index,image:full,part:"torso"},{index,image:part,part:"arm"});
    }else pieces.push({index,image:full,part:"whole"});
  }
  return {clean,pieces};
}

export function compositeCast(layer,image,k,contacts){
  if(!layer.actors.every(a=>a.cut))return performArt(layer,image,k,contacts);
  const cache=images.cutCache??=new Map();
  const slot=layers.indexOf(layer);
  if(!cache.has(slot)){
    const parts=cutPlates(image,layer.actors,ctx.canvas.width===W?2048:960);
    const out=new OffscreenCanvas(parts.clean.width,parts.clean.height);
    cache.set(slot,{...parts,out});
  }
  const {clean,pieces,out}=cache.get(slot),g=out.getContext("2d");
  g.clearRect(0,0,out.width,out.height);g.drawImage(clean,0,0);
  for(const piece of pieces){
    const sub={...layer,solo:layer.actors[piece.index],part:piece.part};
    const posed=performArt(sub,piece.image,k*image.width/piece.image.width,contacts);
    g.drawImage(posed,0,0);
  }
  return out;
}

// Use premultiplied weights when an interpolation footprint crosses a matte.
export function blendCut(src,dst,out,a,b,x,y){
  const u=(1-x)*(1-y)*src[a+3],v=x*(1-y)*src[a+7],r=(1-x)*y*src[b+3],s=x*y*src[b+7];
  const alpha=u+v+r+s;
  dst[out+3]=alpha;
  if(!alpha)return;
  for(let i=0;i<3;i++)dst[out+i]=(u*src[a+i]+v*src[a+4+i]+r*src[b+i]+s*src[b+4+i])/alpha;
}

// A folded arm may run alongside a sleeve. Keep the pixels connected to
// the joint chain, dropping pieces of clothing across a background gap.
export function trimArm(pen,e,c,f){
  const w=pen.canvas.width,h=pen.canvas.height,img=pen.getImageData(0,0,w,h);
  const bytes=img.data,mask=new Uint32Array(bytes.buffer);
  const hand=Math.hypot(f[0]-c[0],f[1]-c[1]);
  const x0=Math.max(0,Math.floor(Math.min(e[0],c[0],f[0])-hand));
  const x1=Math.min(w,Math.ceil(Math.max(e[0],c[0],f[0])+hand));
  const y0=Math.max(0,Math.floor(Math.min(e[1],c[1],f[1])-hand));
  const y1=Math.min(h,Math.ceil(Math.max(e[1],c[1],f[1])+hand));
  const a=e[0]-c[0],b=e[1]-c[1],den=a*a+b*b||1;
  const keep=new Uint8Array(w*h);
  const palm=[.58*c[0]+.42*f[0],.58*c[1]+.42*f[1]];
  function clear(x,y,tx,ty){
    const dx=tx-x,dy=ty-y,n=Math.ceil(Math.hypot(dx,dy));
    let gap=0;
    for(let i=1;i<n;i++){
      const index=Math.floor(y+i*dy/n)*w+Math.floor(x+i*dx/n);
      if(bytes[4*index+3]>35)gap=0;
      else if(++gap>Math.max(1,hand*.03))return false;
    }
    return true;
  }
  for(let y=y0;y<y1;y++)for(let x=x0;x<x1;x++){
    const i=y*w+x;
    if(!mask[i])continue;
    const t=Math.max(0,Math.min(1,((x-c[0])*a+(y-c[1])*b)/den));
    const d=Math.hypot(x-c[0],y-c[1]);
    if(d>hand*.44&&t>.08&&Math.hypot(x-c[0]-t*a,y-c[1]-t*b)>hand*.32)continue;
    if(clear(x,y,c[0]+a*t,c[1]+b*t)||clear(x,y,palm[0],palm[1]))keep[i]=1;
  }
  for(let y=y0;y<y1;y++)for(let x=x0;x<x1;x++)if(!keep[y*w+x])mask[y*w+x]=0;
  pen.putImageData(img,0,0);
}
