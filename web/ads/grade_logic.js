// Display RGB, red travels fastest. The same quantized grid feeds preview and FFmpeg.
export const N = 17;
export const defaults = {look:"clean",mix:100,ev:0,contrast:0,sat:0,warmth:0,tint:0,shadows:0,lights:0};
export const looks = {clean:"Neutral", amber:"Golden hour", coast:"Teal & amber", print:"Faded print", silver:"Silver B&W", night:"Blue hour"};
const clamp = x=>Math.max(0, Math.min(1,x));
export const encode = bytes=>btoa(String.fromCharCode(...bytes));
export const decode = s=>Uint8Array.from(atob(s), c=>c.charCodeAt(0));

export function sample(data,n,r,g,b,out,i) {
  const x = Math.min(n-2,Math.floor(r)), y = Math.min(n-2,Math.floor(g)), z = Math.min(n-2,Math.floor(b));
  const row = 3*n, plane = row*n, at = x*3+y*row+z*plane;
  const u = r-x, v = g-y, w = b-z;
  for (let k=at; k<at+3; k++) {
    const j = k+plane;
    const a = (data[k]*(1-u)+data[k+3]*u)*(1-v)+(data[k+row]*(1-u)+data[k+row+3]*u)*v;
    const d = (data[j]*(1-u)+data[j+3]*u)*(1-v)+(data[j+row]*(1-u)+data[j+row+3]*u)*v;
    out[i++] = a*(1-w)+d*w;
  }
}

function grid(fn) {
  const out = new Uint8ClampedArray(N**3*3);
  let i=0;
  for (let b=0;b<N;b++) for (let g=0;g<N;g++) for (let r=0;r<N;r++) {
    fn(r/(N-1),g/(N-1),b/(N-1),out,i);
    i+=3;
  }
  return out;
}

export function readCube(text) {
  let n=0, data, i=0;
  for (const raw of text.split(/\r?\n/)) {
    const line=raw.split("#")[0].trim();
    if (!line || /^TITLE\s/.test(line)) continue;
    const [key,...parts]=line.split(/\s+/);
    if (key==="LUT_3D_SIZE") {
      if (n || parts.length!==1 || !Number.isInteger(+parts[0]) || +parts[0]<2 || +parts[0]>65)
        throw Error("Choose a 3D .cube with 2–65 points per axis.");
      n=+parts[0]; data=new Float32Array(n**3*3);
    } else if (["DOMAIN_MIN","DOMAIN_MAX"].includes(key)) {
      if (parts.length!==3 || parts.some(x=>+x!==(key==="DOMAIN_MIN"?0:1)))
        throw Error("Only RGB LUTs with a 0–1 domain are supported.");
    } else {
      if (!data || parts.length!==2 || i>=data.length) throw Error("Expected a single 3D .cube file.");
      for (const v of [key,...parts]) {
        if (!Number.isFinite(+v)) throw Error("The LUT contains invalid values.");
        data[i++]=255*clamp(+v);
      }
    }
  }
  if (!data || i!==data.length) throw Error("The LUT is incomplete.");
  return grid((r,g,b,out,j)=>sample(data,n,r*(n-1),g*(n-1),b*(n-1),out,j));
}

export function writeCube(data) {
  const lines=["LUT_3D_SIZE "+N];
  for (let i=0;i<data.length;i+=3) lines.push([0,1,2].map(j=>(data[i+j]/255).toFixed(8)).join(" "));
  return lines.join("\n")+"\n";
}

export function bake(s) {
  const custom=s.look==="custom" ? decode(s.source) : null;
  const mix=s.mix/100, gain=2**(s.ev/22), contrast=1+s.contrast/100;
  const rgb=[0,0,0];
  return grid((r,g,b,out,i)=>{
    const l=.2126*r+.7152*g+.0722*b, toe=(1-l)**2, hi=l*l;
    const curve=l*(1-l)*(l-.5);
    switch (s.look) {
      case "amber": rgb[0]=r*1.04+.04+curve*.45; rgb[1]=g*1.01+.01+curve*.4; rgb[2]=b*.91+.018+curve*.4; break;
      case "coast": rgb[0]=r+.11*l-.06*toe; rgb[1]=g+.047*toe; rgb[2]=b+.095*toe-.095*hi; break;
      case "print": rgb[0]=r*.9+.085; rgb[1]=g*.88+.064; rgb[2]=b*.8+.105; break;
      case "silver": rgb.fill(l+curve*1.25); break;
      case "night": rgb[0]=r*.74; rgb[1]=g*.88+.01; rgb[2]=b*.97+.08; break;
      case "custom": sample(custom,N,r*(N-1),g*(N-1),b*(N-1),rgb,0); break;
      default: rgb[0]=r; rgb[1]=g; rgb[2]=b;
    }
    const tone=s.shadows*.002*toe+s.lights*.002*hi;
    for(let j=0;j<3;j++) {
      const original=j===0?r:j===1?g:b;
      const v=original*(1-mix)+mix*rgb[j]/(custom?255:1);
      const balance=(1-j)*s.warmth*.0012+(j===1?-1:.5)*s.tint*.001;
      rgb[j]=((v*gain-.45)*contrast+.45)+tone+balance;
    }
    const gray=.2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
    for(let j=0;j<3;j++) out[i+j]=255*(gray+(rgb[j]-gray)*(1+s.sat/100));
  });
}
