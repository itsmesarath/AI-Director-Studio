// Stateless frame renderer shared by the Cut monitor and local master writer.
export const defaults = {weather:"clear",density:0,wind:12,light:0,flare:0,leak:0,
  x:70,y:30,focus:0,blur:0,grain:0,glow:0,start:100,middle:100,end:100};
const clamp = v=>Math.max(0,Math.min(1,v));
const smooth = v=>v*v*(3-2*v);
export function envelope(s,t){
  const u=clamp(t)*2;
  return (u<=1?s.start+(s.middle-s.start)*smooth(u):s.middle+(s.end-s.middle)*smooth(u-1))/100;
}
function random(seed){
  let a=seed|0;
  return ()=>{a=(Math.imul(a,1664525)+1013904223)|0;return (a>>>0)/4294967296;};
}
function weather(data,w,h,s,t,m){
  const rng=random(847),rain=s.weather==="rain",snow=s.weather==="snow";
  const n=Math.round((rain?1100:snow?480:175)*s.density/100);
  const unit=Math.max(w,h)/1000;
  for(let i=0;i<n;i++){
    const depth=.25+.75*rng(),speed=depth*(rain?1.13:snow?.114:-.032);
    const dx=s.wind*.0025*depth;
    const px=(rng()+t*dx+(rain?0:Math.sin(t*1.3+i)*.024));
    const py=rng()+t*speed;
    const x=(px-Math.floor(px))*w,y=(py-Math.floor(py))*h;
    const radius=Math.max(.65,unit*depth*(rain?.57:snow?2.8:2.1));
    const len=rain?Math.ceil(24*unit*depth):1;
    const alpha=m*(.13+.55*depth)*(rain?.48:1);
    for(let k=0;k<len;k++){
      const cx=x+k*dx*w/(h*speed),cy=y+k;
      const a=alpha*(rain?Math.sin(Math.PI*k/len):1);
      const r=rain?1:Math.ceil(radius*1.6);
      if(cy>=h) break;
      for(let j=Math.max(0,Math.floor(cy)-r);j<=Math.min(h-1,Math.floor(cy)+r);j++)
        for(let l=Math.max(0,Math.floor(cx)-r);l<=Math.min(w-1,Math.floor(cx)+r);l++){
          const d=((cx-l)**2+(cy-j)**2)/(radius*radius);
          const f=a*clamp(1-d*.47),p=(j*w+l)*4;
          data[p]+=(rain?192-data[p]:255-data[p])*f;
          data[p+1]+=((snow?246:218)-data[p+1])*f;
          data[p+2]+=((rain||snow?255:145)-data[p+2])*f;
        }
    }
  }
}

// Separable sliding window. Use edge replication at the frame boundary.
function diffuse(src,w,h,r,glow){
  const temp=new Uint8ClampedArray(src.length),out=new Uint8ClampedArray(src.length);
  const pass=(input,output,rows,n,step,stride,bright)=>{
    for(let j=0;j<rows;j++){
      const base=j*stride;
      for(let c=0;c<3;c++){
        let sum=0;
        const val=i=>{
          const p=base+Math.max(0,Math.min(n-1,i))*step;
          return bright ? Math.max(0,input[p+c]-160)*2.6 : input[p+c];
        };
        for(let i=-r;i<=r;i++) sum+=val(i);
        for(let i=0;i<n;i++){
          output[base+i*step+c]=sum/(2*r+1);
          sum+=val(i+r+1)-val(i-r);
        }
      }
    }
  };
  pass(src,temp,h,w,4,w*4,glow);
  pass(temp,out,w,h,w*4,4,false);
  return out;
}

export function renderFX(data,w,h,s,frame,frames) {
  const m=envelope(s,frame/Math.max(1,frames-1));
  if(!m) return;
  const t=frame/24, scale=Math.max(w,h);
  const soft=s.focus?diffuse(data,w,h,Math.max(1,Math.round(scale*.007)),false):null;
  const halo=s.glow?diffuse(data,w,h,Math.max(2,Math.round(scale*.013)),true):null;
  const raw=s.blur?data.slice():null;
  const rng=random(frame+918),lx=s.x/100,ly=s.y/100;
  const fog=s.weather==="fog"?m*s.density*.006:0;
  const leak=s.leak*m*.009,flare=s.flare*m*.01,light=s.light*m*.009;
  const row=new Float32Array(w);
  for(let x=0;x<w;x++)row[x]=fog?Math.sin(x/w*8+t*.34)*.1:0;
  for(let y=0;y<h;y++){
    const v=y/h,dy=(v-ly)*h/scale;
    const mist=fog*(.78+.16*Math.sin(v*10-t*.3));
    for(let x=0;x<w;x++){
      const u=x/w,dx=(u-lx)*w/scale,p=(y*w+x)*4;
      const d=dx*dx+dy*dy;
      const b=soft?m*s.focus*.01*smooth(clamp((Math.sqrt(d)-.08)/.25)):0;
      const a=light/(1+d*13);
      const f=flare?flare*(1.55/(1+d*1380)+.24/(1+dy*dy*76000+dx*dx*6)
        +.28*clamp(1-160*((u-(1-lx))**2+(v-(1-ly))**2))):0;
      const l=leak?leak/(1+16*((lx<.5?u:1-u)+.16*v-.04*Math.sin(t))**2):0;
      const haze=mist+fog*row[x];
      const grit=s.grain?(rng()+rng()-1)*s.grain*.38*m:0;
      for(let c=0;c<3;c++){
        let z=data[p+c];
        if(raw){
          let total=0;
          for(let k=-3;k<=3;k++){
            const along=Math.round(k*s.blur*scale*.00004);
            const xx=Math.max(0,Math.min(w-1,x+along));
            total+=raw[p+4*(xx-x)+c];
          }
          z+=(total/7-z)*m;
        }
        if(soft)z+=(soft[p+c]-z)*b;
        z+=((c===0?191:c===1?211:226)-z)*haze;
        const add=(a+f)*(c===0?1:c===1?.79:.49)+l*(c===0?1:c===1?.32:.12)
          +(halo?halo[p+c]*s.glow*m*(c===0?.00005:c===1?.000018:.000008):0);
        data[p+c]=z+(255-z)*Math.min(1,add)+grit;
      }
    }
  }
  if(s.weather!=="clear" && s.weather!=="fog" && s.density) weather(data,w,h,s,t,m);
}
