// The generated script carries this toolkit to other Studio projects, including offline exports.
export function makeArt(){
  function col(hex,brightness=1,alpha=1){
    const c=String(hex).replace("#","");
    if(!/^[a-f0-9]{6}$/i.test(c))return hex;
    const rgb=[0,2,4].map(n=>Math.min(255,Math.round(parseInt(c.slice(n,n+2),16)*brightness)));
    return "rgba("+rgb.join(",")+","+alpha+")";
  }
  function sky(colors){
    const grad=ctx.createLinearGradient(0,0,0,H);
    colors.forEach((c,i)=>grad.addColorStop(i/Math.max(1,colors.length-1),c));
    ctx.fillStyle=grad;ctx.fillRect(0,0,W,H);
  }
  function glow(x,y,r,color,alpha=1){
    if(!(r>0))return;
    const g=ctx.createRadialGradient(x,y,0,x,y,r);
    for(const [a,b] of [[0,1],[.14,.62],[.42,.19],[1,0]])g.addColorStop(a,col(color,1,b));
    ctx.save();ctx.globalAlpha*=alpha;circle(x,y,r,g);ctx.restore();
  }
  function poly(points,fill,stroke,width=1,close=true){
    if(!points.length)return;
    ctx.beginPath();ctx.moveTo(...points[0]);
    for(let i=1;i<points.length;i++)ctx.lineTo(...points[i]);
    if(close)ctx.closePath();
    if(fill){ctx.fillStyle=fill;ctx.fill();}
    if(stroke&&width>0){ctx.strokeStyle=stroke;ctx.lineWidth=width;ctx.stroke();}
  }
  const line=(points,color,width)=>poly(points,null,color,width,false);
  const noise=x=>mix(rand(Math.floor(x)),rand(Math.floor(x)+1),ease(x-Math.floor(x)));
  const wave=(x,time)=>.56*Math.sin(2.4*x-time*1.6)+.29*Math.sin(6*x+time*2.7)+.15*Math.sin(13*x-time*4.5);
  function ball(x,y,r,color){
    if(!(r>0))return;
    const g=ctx.createRadialGradient(x-.35*r,y-.38*r,.02*r,x,y,r);
    g.addColorStop(0,"#fff8df");g.addColorStop(.21,col(color,1.35));g.addColorStop(.58,color);
    g.addColorStop(.94,col(color,.29));g.addColorStop(1,col(color,.55));circle(x,y,r,g);
  }
  function camera(eye,look,fov=45){
    const unit=a=>a.map(v=>v/(Math.hypot(...a)||1)),sub=(a,b)=>a.map((v,i)=>v-b[i]);
    const cross=([x,y,z],[a,b,c])=>[y*c-z*b,z*a-x*c,x*b-y*a];
    const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
    const z=unit(sub(look,eye)),x=unit(cross(z,Math.abs(z[1])>.999?[0,0,-1]:[0,1,0])),y=cross(x,z);
    const focal=H/(2*Math.tan(fov*Math.PI/360));
    return point=>{
      const v=sub(point,eye),depth=dot(v,z);
      if(depth<.001)return null;
      const scale=focal/depth;
      return [W/2+dot(v,x)*scale,H/2-dot(v,y)*scale,scale,depth];
    };
  }
  function disk(x,y,r,color,alpha=1){
    ctx.save();ctx.globalAlpha*=alpha;circle(x,y,r,color);ctx.restore();
  }
  return {sky,glow,poly,line,noise,wave,ball,camera,circle:disk};
}

const prefix="// AnimCode Pure · 1 ";
const split="\n// --- Studio drawing helpers ---\n";
export function compileProgram(r){
  return prefix+JSON.stringify({goal:r.goal,beats:r.beats})+"\nconst art=makeArt();\n"+r.code.trim()+split+makeArt.toString();
}
export function readProgram(code){
  if(!code.startsWith(prefix))return null;
  try{
    const meta=JSON.parse(code.split("\n")[0].slice(prefix.length));
    const i=code.lastIndexOf(split),start=code.indexOf("\nconst art=makeArt();\n");
    if(i<0||start<0)return null;
    return {goal:meta.goal,beats:meta.beats,program:code.slice(start+"\nconst art=makeArt();\n".length,i)};
  }catch{return null;}
}
