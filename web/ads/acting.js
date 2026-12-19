// A neutral rehearsal mask. All motion is a function of cut time, including on seek.
function ease(x){
  const u=Math.max(0,Math.min(x,1));
  return u*u*(3-2*u);
}
export function poseAt(play,t){
  const q=play.cue,age=t-play.response;
  const attention=play.held?1:ease((t-play.beat)/.14);
  const reaction=ease(age/Math.min(.42,Math.max(.06,play.seconds-play.response-.05)));
  const blink=play.blink==null?0:1-ease(Math.abs(t-play.blink)/.095);
  const inhale=Math.sin(1.9*t)*.5;
  const breath=q.breath==="catch"?inhale+2*ease(age/.14)*(1-ease((age-.3)/.65)):
    q.breath==="release"?inhale-1.6*ease(age/.65):q.breath==="quiet"?inhale*.32:inhale;
  return {attention,reaction,breath,blink,dx:play.dx*attention,dy:play.dy*attention,entry:play.entry,
    weight:reaction*[0,.52,.79,1][q.strength],emotion:q.expression};
}

function mask(c,p){
  function shade(x,y,r,light,dark){
    const g=c.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,light);g.addColorStop(1,dark);return g;
  }
  function line(path,color,w=2){c.strokeStyle=color;c.lineWidth=w;c.stroke(new Path2D(path));}
  function fill(path,color){c.fillStyle=color;c.fill(new Path2D(path));}
  function oval(x,y,w,h,color){
    c.fillStyle=color;c.beginPath();c.ellipse(x,y,w,h,0,0,Math.PI*2);c.fill();
  }
  const amount=key=>(p.emotion===key?p.weight:0)+(p.entry===key?.65*(1-p.reaction):0);
  const sad=amount("sadness")+.7*amount("tears"),lift=amount("surprise"),worry=amount("concern"),
    firm=amount("resolve"),relax=amount("relief"),smile=amount("warmth")*.58+amount("joy")+.15*relax;
  const rise=p.breath*3;
  c.lineCap="round";
  fill("M-45 54 L-50 144 Q0 202 50 144 L45 54Z",shade(-18,137,64,"#e8ac81","#753d38"));
  c.save();c.translate(0,-rise);
  fill("M-201 231 Q-182 164 -126 155 L-55 130 Q0 169 55 130 L126 155 Q182 164 201 231Z",
    shade(-106,163,231,"#4c6874","#0e1c2a"));
  fill("M-60 119 Q0 151 60 119 L72 151 Q0 189 -72 151Z",shade(-63,121,125,"#374c58","#101d29"));
  line("M-60 119 Q0 151 60 119","#79929a",1);
  c.restore();
  c.save();c.translate(3*p.dx,4*p.dy-rise*.23);c.rotate(.034*p.dx+.022*sad);
  for(const s of [-1,1])oval(90*s,10,14,30,shade(87*s,5,25,"#b56450","#804239"));
  fill("M-94 -24 C-103 -165 100 -171 94 -24 L83 44 Q76 77 30 103 Q0 119 -30 103 Q-76 77 -83 44Z",
    shade(-31,-41,137,"#ffe2ac","#ad5f4c"));
  fill("M-94 4 C-101 -34 -119 -94 -67 -116 Q-28 -159 50 -132 Q117 -117 94 0 L82 -14 Q80 -61 48 -78 Q1 -49 -59 -56 Q-79 -50 -84 -11Z",
    shade(-67,-108,135,"#63413c","#211e29"));
  line("M-90 -62 Q-76 -110 15 -113 M-64 -73 Q11 -69 52 -98","#fbae7c42",2);
  c.translate(p.dx*8,p.dy*4);
  for(const s of [-1,1]){
    c.save();c.translate(38*s,-4);c.scale(s,1);
    oval(4,30,36,22,shade(2,30,34,"#ce533d58","#cf594100"));
    const open=(1-p.blink)*(1+.44*lift-.31*smile-.19*worry-.23*firm-.12*relax);
    const low=13*open-3*smile,high=22*open;
    const eye="M-22 4 Q-4 "+(-high)+" 22 0 Q3 "+low+" -22 4Z";
    line("M-24 0 Q-10 "+(-high-9)+" 22 -6","#82413277",1.6);
    c.save();c.clip(new Path2D(eye));
    fill(eye,"#fff1d8");
    const x=-2+7*s*p.dx,y=4*p.dy;
    oval(x,y,10,11,"#202331");oval(x,y,8,9,"#487675");oval(x,y,5,6,"#132131");
    oval(x-3*s,y-4,2.1,2.1,"#fff5d8");
    c.restore();
    line("M-22 4 Q-4 "+(-high)+" 22 0","#422835",2.7);
    line("M-20 6 Q4 "+(low+5)+" 21 3","#aa5b47",1.4);
    if(amount("tears")){
      c.globalAlpha=amount("tears")*(1-p.blink);
      line("M-17 6 Q5 11 17 4","#ccfaff",3);oval(-9,8,3,1,"white");c.globalAlpha=1;
    }
    const inner=-25-11*sad-9*lift+7*firm+6*worry+2*relax;
    const arch=-40-13*lift-3*worry+5*relax;
    fill("M"+(-23-4*worry)+" "+inner+" Q1 "+arch+" 30 -22 Q10 "+(arch-9)+" -24 "+(inner-7)+"Z","#4d2e30");
    c.restore();
  }
  line("M-6 10 L-10 30 Q-2 37 10 32","#9b4e4285",2);
  line("M-3 28 L1 29","#ffdaaa",3);
  const corner=60-smile*14+sad*8+worry*3;
  const width=26+smile*9-firm*4;
  fill("M-"+width+" "+corner+" Q0 48 "+width+" "+corner+" Q0 "+(77-8*firm)+" -"+width+" "+corner,"#ae5348");
  line("M-"+width+" "+corner+" Q0 "+(57+smile*10)+" "+width+" "+corner,"#602d34",2+3*lift);
  line("M-9 64 Q0 66 8 64","#f09e7b",1.6);
  c.restore();
}

export function drawPerformance(canvas,play,t){
  const c=canvas.getContext("2d");
  c.save();c.scale(canvas.width/600,canvas.height/400);
  const g=c.createLinearGradient(0,0,600,400);
  g.addColorStop(0,"#294451");g.addColorStop(.6,"#152432");g.addColorStop(1,"#110f1b");
  c.fillStyle=g;c.fillRect(0,0,600,400);
  const p=poseAt(play,t),pair=play.cue.gaze==="mutual",sign=play.dx||1;
  function actor(x,pose){
    c.save();c.translate(x,197);if(pair)c.scale(.8,.8);mask(c,pose);c.restore();
  }
  if(pair){
    actor(300-135*sign,{...p,dx:sign*p.attention});
    actor(300+135*sign,{...p,dx:-sign*p.attention,dy:-p.dy,blink:0,breath:0,
      entry:null,emotion:play.sharedSmile?"warmth":"neutral",weight:p.reaction*.75});
  }else actor(300,p);
  c.restore();
}
