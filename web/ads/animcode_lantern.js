// Original offline scene, written against the same API as AI-authored films.
function sail(){
// A procedural, single-take landscape study. The surface and the hull share a wave field.
const {poly,line,sky,noise,wave,glow}=art;
const w=1600,h=900,water=578,moon=1010-34*u,sec=t,pi=Math.PI;
const sin=Math.sin,cos=Math.cos,drift=ease(u),wind=sin(1.7*t);
ctx.scale(W/w,H/h);
function wash(y,b,stops){
  const g=ctx.createLinearGradient(0,y,0,b);
  for(const [p,c] of stops)g.addColorStop(p,c);
  return g;
}
function rect(x,y,a,b,c){ctx.fillStyle=c;ctx.fillRect(x,y,a,b);}
function disk(x,y,r,c){circle(x,y,Math.max(.001,r),c);}
function light(x,y,r,c,a){glow(x,y,r,c,a);}
function oval(x,y,rx,ry,c){ctx.beginPath();ctx.ellipse(x,y,rx,ry,0,0,TAU);ctx.fillStyle=c;ctx.fill();}
const gold="#ffd391",ink="#091626";
rect(0,0,w,h,wash(0,water,[[0,"#080f2b"],[.33,"#143c60"],[.66,"#488396"],[.92,"#ecad82"],[1,"#eeb78e"]]));
for(let i=0;i<580;i++){
  const x=rand(i)*w-7*u,y=rand(845+i)*390,r=rand(i+91);
  ctx.globalAlpha=(.25+.35*r+.15*sin(i+t*2))*(1-y/410);
  disk(x,y,.23+r*.99,"#ebfaff");
}
ctx.globalAlpha=1;
light(moon,245,488,"#ffd896",.44);
light(moon,245,240,"#fff0ad",.43);
disk(moon,245,133,wash(110,380,[[0,"#fffad9"],[.75,"#ffdd9e"],[1,"#ffb060"]]));
ctx.save();ctx.clip();
for(let j=0;j<620;j++){
  const x=moon+(rand(j+40)-.5)*280,y=110+rand(j+314)*276;
  oval(x,y,rand(j+3)*17,rand(j+121)*7,"#da94400c");
}
ctx.restore();
for(let j=0;j<36;j++){
  const y=170+rand(j+62)*253, x=rand(j+390)*w-90-12*u;
  const length=65+rand(j+533)*230;
  poly(Array.from({length:42},(_,i)=>[x+i/41*length,y-(1+noise(i*.19+j)*10)*sin(pi*i/41)]),"#ffc8911d");
}
function pine(x,y,height,c,seed){
  const top=y-height;
  rect(x-height*.013,top,height*.026,height,c);
  for(let i=0;i<8;i++){
    const a=top+i*height*.091,b=height*(.046+i*.016);
    poly([[x,a],[x+b*.48,a+height*.12],[x+b*(.8+rand(seed+i)*.45),a+height*.205],
      [x+b*.42,a+height*.19],[x+b*.6,a+height*.218],[x,a+height*.205],
      [x-b,a+height*.224],[x-b*.72,a+height*.168],[x-b*.9,a+height*.186]],c);
  }
}
function ridge(i,base,relief,top,bottom,trees){
  const f=x=>base-relief*(.56*noise(x*.004+i*42)+.28*noise(x*.013+i*20)+.1*noise(x*.036)+.06*noise(x*.2+7))+
    Math.max(0,1-Math.abs(x-moon)/530)*relief*.45;
  const p=[];
  for(let x=-4;x<=w+6;x+=3)p.push([x,f(x+u*(8+i*12))]);
  const c=wash(base-relief,water,[[0,top],[1,bottom]]);
  poly([...p,[w+6,water+1],[-4,water+1]],c);
  for(let k=1;k<p.length-1;k++){
    const [x,y]=p[k],rise=p[k-1][1]-y;
    if(rise>1)poly([[x-4,y+rise],[x,y],[x-24-20*rand(k),y+46*rand(k)]],"#ffebc20f");
    if(trees&&y<water)pine(x,y+3,4+rand(k+325)*trees,c,k*19);
  }
}
ridge(0,405,245,"#436481","#ebb392",0);
ridge(1,463,221,"#264968","#9f8c87",0);
ridge(2,535,182,"#193959","#567380",15);
ridge(3,570,133,"#123348","#2f5866",23);
for(let j=0;j<14;j++){
  const x=1420-j*25-u*480,y=215+j*5.7+sin(j*3.1)*34+20*sin(t*.4+j);
  const a=sin(5.4*t+j)*5;
  line([[x-8,y-a],[x-4,y-2],[x,y+1],[x+5,y-3],[x+9,y-a]],"#162437",1.3);
}
function tower(x,y,s,c){
  ctx.save();ctx.translate(x,y);ctx.scale(s,s);
  rect(-2,-162,4,162,c);
  for(let j=0;j<4;j++){
    const r=51-j*7,b=-j*30;
    rect(-r*.57,b-32,r*1.14,36,c);
    for(let i=-2;i<=2;i++)rect(i*r*.19-3,b-15,4,7,i%2?gold:"#ef9452");
    const roof=new Path2D();
    roof.moveTo(-r,b-33);roof.quadraticCurveTo(-r*.67,b-23,0,b-54);
    roof.quadraticCurveTo(r*.67,b-23,r,b-33);roof.lineTo(r*.7,b-24);roof.lineTo(-r*.7,b-24);roof.closePath();
    ctx.fillStyle=c;ctx.fill(roof);
  }
  disk(0,-153,4,c);ctx.restore();
}
for(const side of [-1,1]){
  ctx.save();ctx.translate(side===1?0:w,0);ctx.scale(side,1);
  const edge=(side>0?435:355)-u*78*side,c="#102b40";
  const height=x=>water-4-100*(1-x/edge)*(1+.4*noise(x*.06));
  const shore=[];
  for(let x=-5;x<=edge;x+=4){
    const y=height(x);shore.push([x,y]);pine(x,y+7,10+rand(518+x)*65*(1-x/edge),c,x*24);
  }
  poly([...shore,[edge+20,water+1],[-5,water+1]],c);
  if(side<0)tower(edge*.62,height(edge*.62)+8,.85,c);
  for(let j=0;j<35;j++){
    const x=rand(j+82)*edge,y=height(x)+rand(j+16)*(water-height(x))*.8;
    rect(x,y,3,2,gold);light(x,y,10,"#ff832a",.51);
  }
  ctx.restore();
}
const bx=420+610*u,depth=.9+.15*drift;
const surf=x=>wave(x*.01,t)*6;
const by=water+surf(bx);
function boat(){
  ctx.save();ctx.translate(bx,by);ctx.scale(depth,depth);ctx.rotate((surf(bx+64)-surf(bx-64))/130);
  const mast="#281d27";
  for(const [x,y] of [[-36,-270],[58,-197]]){
    line([[x,0],[x,y]],mast,5);
    line([[x,y+15],[x+108,-25]],mast,1);
    line([[x,y+18],[x-104,-26]],mast,1);
    const tall=x<0?1:.63;
    ctx.save();ctx.translate(x,y+6);ctx.scale(tall,tall);
    const rib=(j,side)=>[side>0?34+22*sin(j*.32)+wind*1.5:-32-45*sin(.25*j)-j*1.9,17+j*24+(side<0?21-2*j:0)];
    for(let j=0;j<8;j++){
      const a=rib(j,-1),b=rib(j,1),c=rib(j+1,1),d=rib(j+1,-1);
      const g=ctx.createLinearGradient(a[0],a[1],b[0],b[1]);
      g.addColorStop(0,"#6b2031");g.addColorStop(.4,"#be352a");g.addColorStop(.85,"#f76b30");g.addColorStop(1,"#ffc46c");
      poly([a,b,c,d],g,mast,1.4);
      line([a,b],"#ffc468",1.7);
      for(let m=1;m<=4;m++)line([[mix(a[0],b[0],m/5),mix(a[1],b[1],m/5)],[mix(d[0],c[0],m/5),mix(d[1],c[1],m/5)]],"#57212a61",1);
    }
    line([[0,-5],[0,227]],mast,4);
    poly([[0,0],[-27,wind*4-2],[-61,5+sin(5*t)*6],[-37,9],[-15,7],[0,11]],"#d13c30");
    ctx.restore();
  }
  poly([[-165,-32],[-132,-23],[42,-20],[124,-32],[177,-48],[133,-3],[109,7],[-119,6]],ink);
  line([[-161,-31],[-100,-21],[41,-20],[120,-31],[173,-47]],gold,2.4);
  line([[-138,-16],[-68,-10],[65,-12],[146,-26]],"#9f4b35",3);
  rect(-108,-53,80,31,mast);
  poly([[-122,-51],[-94,-65],[-52,-65],[-13,-49]],ink);
  for(let i=0;i<6;i++)rect(-99+i*12,-46,8,17,"#ffb246");
  light(-64,-37,67,"#ff6c14",.73);
  for(let i=0;i<4;i++){
    const x=12+i*32;
    line([[x,-24],[x,-50]],mast,2);disk(x,-49,4,"#fff9c8");light(x,-49,15,"#ff7925",.8);
  }
  ctx.restore();
}
boat();
// Scan the rendered skyline into water only after the moving silhouettes are complete.
const reflection=new OffscreenCanvas(w,water);
reflection.getContext("2d").drawImage(ctx.canvas,0,0,w,h);
rect(0,water,w,h-water,wash(water,h,[[0,"#41838c"],[.28,"#185276"],[1,"#041630"]]));
for(let y=0;y<h-water;y++){
  const p=y/(h-water),dx=(3+27*p)*wave(y*.13,t)+(4+p*36)*(noise(y*.66+t)-.5);
  const sy=Math.max(2,water-1-y*1.14+wave(y*.03,t)*p*16);
  ctx.globalAlpha=.78-p*.51;
  ctx.drawImage(reflection,0,sy-1,w,1.8,dx-26,y+water,w+52,1.25);
}
ctx.globalAlpha=1;
for(let i=0;i<3200;i++){
  const p=rand(i*49+12),y=water+(h-water)*p,x=rand(i+4431)*w;
  const z=sin(x*.07+y*4+t*2+rand(i)*5),shine=Math.max(0,1-Math.abs(x-moon+z*44)/(60+178*p));
  const l=(2+p*31)*rand(734+i);
  ctx.globalAlpha=(.44+.4*z)*(.25+.68*shine);
  rect(x+11*sin(t+i),y,l,.5+1.6*p,shine>.3?"#ffdb93":i%3?"#72b5c5":"#030f22");
}
ctx.globalAlpha=1;
for(let i=0;i<165;i++){
  const age=(rand(i)+t*.42)%1,s=i%2?1:-1;
  const x=bx-110-166*age+rand(i+9)*57;
  const y=water+3+(20+s*18)*age+3*wave(i,t);
  ctx.globalAlpha=(1-age)*.72;rect(x,y,5+20*age,1,"#b7e9dd");
}
ctx.globalAlpha=1;
// Near floating lights give scale and parallax.
for(let i=0;i<27;i++){
  const p=rand(i+300),x=rand(i+899)*1950-270*u*p-60;
  const y=water+24+264*p+wave(x*.01,t)*p*7,s=3+p*p*13;
  light(x,y,s*3,"#ff862e",.6);
  rect(x-s*.62,y-s*1.6,s*1.24,s*1.6,"#ff8534");
  rect(x-s*.33,y-s*1.48,s*.68,s*1.35,"#fff2a1");
  rect(x-s,y,2*s,2.4,"#361c30");
  for(let n=1;n<14;n++){
    ctx.globalAlpha=.68-n*.048;
    rect(x-s*.4+sin(n+t*4)*s*.4,y+n*s*.22,s*.95,s*.13,"#ffb044");
  }
  ctx.globalAlpha=1;
}
const lens=ctx.createRadialGradient(800,452,320,800,452,937);
lens.addColorStop(0,"#03071b00");lens.addColorStop(1,"#03071b99");rect(0,0,w,h,lens);
}
export const lantern={
  title:"Lantern Reach",aspect:"16:9",fps:24,frames:240,size:1080,
  goal:"A red sailing junk crosses an alpine lake under a rising amber moon with floating lanterns.",
  beats:["The boat leaves the dark shore.","The wind tips its sails beneath a flock of birds.","Lanterns drift past as the boat reaches the moonlight."],
  code:sail.toString().slice(sail.toString().indexOf("{")+1,-1).trim()
};
