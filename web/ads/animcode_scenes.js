// These originals are opened as editable JavaScript. No network assets or models.
function harbor(){
  // Golden hour · every shape is drawn in code.
  // Optional image 0 becomes the distant landscape.
  const sea = H * .59, unit = Math.min(W,H);
  const {sin,cos,pow} = Math;
  const sunX = W*.64, sunY = H*(.395+.024*u);
  const fade = (y,end,colors) => {
    const g=ctx.createLinearGradient(0,y,0,end);
    colors.forEach((v,i)=>g.addColorStop(i/(colors.length-1),v));
    return g;
  };
  const path = (pts,c) => {
    ctx.beginPath();
    for(const [x,y] of pts) ctx.lineTo(x,y);
    ctx.closePath();ctx.fillStyle=c;ctx.fill();
  };
  ctx.fillStyle=fade(0,sea,["#394677","#9a7293","#f69279","#ffdb9a"]);
  ctx.fillRect(0,0,W,H);
  cover(0,1.08+.04*u,.45+.25*u,.5,.75);
  const halo=ctx.createRadialGradient(sunX,sunY,0,sunX,sunY,unit*.52);
  halo.addColorStop(0,"#fff8bce6");
  halo.addColorStop(.38,"#ffb85a66");
  halo.addColorStop(1,"#ff995500");
  circle(sunX,sunY,unit*.52,halo);
  circle(sunX,sunY,unit*.088,"#fff6c1");
  for(let i=0;i<48;i++){
    const x=(W*rand(i)+t*8)%(W*1.3)-.12*W,y=sea*rand(i+44);
    ctx.fillStyle=i%3?"#ffcab329":"#ffe6b731";
    ctx.beginPath();
    ctx.ellipse(x,y,W*(.02+.14*rand(i+10)),unit*(.001+.005*rand(i+41)),0,0,TAU);
    ctx.fill();
  }
  // Three receding headlands.
  for(let j=0;j<3;j++){
    const points=[[0,sea]];
    for(let i=0;i<=300;i++){
      const x=i/300, a=x*10+t*.01*(j+1)+j*2;
      const ridge=.13+.05*sin(a)+.025*sin(2.3*a)+.008*sin(9*a)+rand(i+j)*.005;
      const y=sea-H*(ridge*(.2+Math.abs(x-.62)*2.1)-j*.032);
      points.push([W*x,y]);
    }
    path([...points,[W,sea]],["#a86879","#694565","#392f51"][j]);
  }
  ctx.fillStyle=fade(sea,H,["#ffa36e","#b56578","#58446a","#202541"]);
  ctx.fillRect(0,sea,W,H-sea);
  // Perspective ripples and the broken sunlight path.
  for(let i=0;i<1250;i++){
    const z=pow(rand(i+26),1.6), y=sea+(H-sea)*z;
    const x=W*rand(i)+unit*.012*sin(t*1.7+i);
    const gleam=Math.abs(x-sunX)<unit*(.035+.16*z)*rand(17+i);
    ctx.globalAlpha=(.45+.32*sin(t*3+i*42))*(gleam?1:.45);
    ctx.fillStyle=gleam?"#fff0a8":i%2?"#ffc3a0":"#302445";
    ctx.fillRect(x,y,unit*(.002+(.01+.082*z)*rand(i+2)),unit*(.0007+.003*z));
  }
  ctx.globalAlpha=1;
  // Sailboat, wake and a reflected silhouette.
  const x=W*(.19+.44*u), y=H*.72+unit*.006*sin(t*2.7);
  const size=unit*.24;
  ctx.save();ctx.translate(x,y);ctx.scale(size,size);
  for(let i=1;i<34;i++){
    const a=sin(t*2+i*.45)*.045;
    ctx.fillStyle=i<10?"#372342a8":"#48264662";
    ctx.fillRect(a-.24+i*.006,i*.015,.48-i*.011,.009);
  }
  for(let i=0;i<36;i++){
    const r=(i/36+u*4)%1;
    ctx.fillStyle="#ffd6a39c";
    ctx.fillRect(-.24-r*.95,.04*r*sin(i*123),.08*(1-r),.006);
  }
  ctx.rotate(.045*sin(t*2.7-.5));
  path([[-.32,-.082],[.35,-.11],[.20,0],[-.21,0]],"#181a34");
  path([[-.31,-.08],[.35,-.11],[.32,-.087],[-.30,-.064]],"#ffc083");
  ctx.fillStyle="#30213a";ctx.fillRect(-.025,-1,.014,.96);
  path([[-.04,-.96],[-.04,-.15],[-.33,-.15],[-.18,-.56]],"#ae3e49");
  path([[0,-.92],[.30,-.175],[0,-.16]],"#fff2c7");
  path([[.008,-.88],[.11,-.18],[0,-.16]],"#f9ab6a");
  path([[-.02,-1],[-.22,-.97+.01*sin(t*7)],[-.02,-.94]],"#eb5440");
  ctx.restore();
  // Gulls bank across the light.
  for(let i=0;i<7;i++){
    const bx=W*(.11+.48*u+.23*rand(i+12)), by=H*(.195+.17*rand(i+8))+.009*unit*sin(t*2+i);
    const span=unit*(.008+.012*rand(i+3)), tip=span*(.54*sin(t*4+i)-.25);
    ctx.beginPath();ctx.moveTo(bx-span,by+tip);
    ctx.quadraticCurveTo(bx-span*.36,by-span*.5,bx,by);
    ctx.quadraticCurveTo(bx+span*.49,by-span*.48,bx+span,by+tip);
    ctx.lineWidth=unit*.0023;ctx.strokeStyle="#39283d";ctx.stroke();
  }
}

function gallery(){
  // Add images in the tray. Each gets an equal share of the film.
  const count=images.length, cursor=u*count;
  const i=Math.min(count-1,Math.floor(cursor));
  const q=cursor-i;
  if(count){
    cover(i,1.03+.12*q,q,.45);
    if(i<count-1) cover(i+1,1.03,0,.45,key(q,.72,1));
  }else{
    const g=ctx.createLinearGradient(0,0,W,H);
    g.addColorStop(0,"#133945");g.addColorStop(1,"#235964");
    ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
    for(let j=0;j<10;j++)circle(W*rand(j),H*rand(j+6),H*(.13+.05*Math.sin(t+j)),"#ffcfa01c");
  }
  const shade=ctx.createLinearGradient(0,0,0,H);
  shade.addColorStop(.45,"#121c2800");shade.addColorStop(1,"#071522ba");
  ctx.fillStyle=shade;ctx.fillRect(0,0,W,H);
  ctx.fillStyle="#fff6e5";
  ctx.font="italic "+Math.min(W,H)*.078+"px Georgia";
  ctx.fillText("A moment in time",W*.075,H*(.86-.025*ease(u)));
  ctx.fillRect(W*.08,H*.90,W*.12*(.3+.7*ease(u)),2);
}

function rain(){
  // A soft push in, with independent layers of rain.
  const s=Math.min(W,H);
  ctx.fillStyle="#152d40";ctx.fillRect(0,0,W,H);
  if(images.length)cover(0,1.04+.08*ease(u),.5,.5);
  else{
    for(let i=0;i<45;i++){
      const x=W*rand(i), y=H*(.3+.6*rand(i+51));
      ctx.fillStyle=i%2?"#233e54":"#0b1c2a";
      ctx.fillRect(x,y,.13*W,H);
      for(let j=0;j<8;j++){
        ctx.fillStyle=rand(i*22+j)>.6?"#ffd397":"#315067";
        ctx.fillRect(x+.02*W,y+.05*H+j*.06*H,.012*W,.02*H);
      }
    }
  }
  ctx.fillStyle="#07254147";ctx.fillRect(0,0,W,H);
  for(let i=0;i<660;i++){
    const speed=.35+rand(i+5), z=(rand(i+25)+speed*t)%1;
    const x=(rand(i)*1.3-z*.15)*W, y=z*H;
    ctx.strokeStyle="rgba(215,237,255,"+(.08+.27*rand(i+8))+")";
    ctx.lineWidth=s*.0013*speed;
    ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x-s*.005*speed,y+s*.031*speed);ctx.stroke();
  }
}

function orbit(){
  // A parametric ribbon in perspective.
  const s=Math.min(W,H);
  ctx.fillStyle="#0a1124";ctx.fillRect(0,0,W,H);
  cover(0,1.06,.5,.5,.25);
  for(let i=0;i<750;i++){
    const a=i/750*TAU, b=3*a+u*TAU;
    const z=Math.cos(b), r=s*(.33+.108*Math.sin(b));
    const x=W/2+r*Math.cos(2*a+u*TAU);
    const y=H/2+r*Math.sin(2*a+u*TAU)*.8+z*.06*s;
    circle(x,y,s*(.006+.0045*z),"hsla("+(170+95*z)+",89%,72%,.8)");
  }
}
function blank(){
  // One frame at a time. t is seconds, u is progress from 0 to 1.
  ctx.fillStyle="#131728";
  ctx.fillRect(0,0,W,H);
  cover(0,1+.12*u);
  circle(W*mix(.2,.8,ease(u)), H*.5, H*.055, "#f5c46b");
}
export const examples=[
  ["Golden passage",harbor],["Image sequence",gallery],["Monsoon",rain],["Orbital",orbit],["Blank canvas",blank]
].map(([title,fn])=>({title,code:fn.toString().slice(fn.toString().indexOf("{")+1,-1).trimEnd().replace(/^  /gm,"").trim()}));
