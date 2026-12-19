// The same pose library, path coordinates and frame windows drive MP4 export.
export function fadeAt(r,f){
  for(const [fade,at] of [[r.fade_in,f],[r.fade_out,r.spec.frames-1-f]]){
    if(fade&&at<fade.frames)return {color:fade.color,alpha:1-at/(fade.frames-1)};
  }
  return null;
}
export function position(actor,t,view){
  const [x,y]=actor.start,[u,v]=actor.end;
  return {x:(x+(u-x)*t-view.x)/view.scale,y:(y+(v-y)*t-view.y)/view.scale,
    height:actor.height*(1+(actor.scale-1)*t)/view.scale};
}
export function armLine(actor,index,f,line){
  if(actor.profile&&(index===1||index===3))line=line.map(([x,y])=>[.35*x,y]);
  const arm=index===1?actor.arms?.["-1"]:index===3?actor.arms?.["1"]:null;
  return arm?[...line.slice(0,2),arm[f].slice(0,2),arm[f].slice(2)]:line;
}
export function paint(g,data,r,f,show,view){
  const {width:w,height:h}=g.canvas;
  const t=f/Math.max(1,r.spec.frames-1);
  const diagram=r.diagram&&!(r.second&&f*100>=r.spec.frames*r.spec.change);
  g.save();
  if(show){
    g.fillStyle="#101b25";g.fillRect(0,0,w,h);
    g.strokeStyle="#263745";g.lineWidth=2;
    const horizon=h*.48;
    g.beginPath();
    for(let i=-12;i<=12;i++){
      g.moveTo(w*.5,horizon);g.lineTo(w*(.5+i*.18),h);
      if(i>=0){
        const dy=horizon+(h-horizon)*(i/12)**2;
        g.moveTo(0,dy);g.lineTo(w,dy);
      }
    }
    g.stroke();
    g.strokeStyle="#69809370";g.strokeRect(w*.05,h*.05,w*.9,h*.9);
  }
  if(diagram||show){
    const font=Math.max(14,Math.round(Math.min(w,h)/(show?22:38)));
    const labels=[];
    g.font="600 "+font+"px system-ui";
    g.lineJoin="round";
    for(const a of (show||!r.plate?r.actors:[])){
      const projection=r.board?{x:0,y:0,scale:1}:view;
      const pt=position(a,t,projection);
      const grip=a.gripPath?.[f];
      if(grip){pt.x=(grip[0]-projection.x)/projection.scale;pt.y=(grip[1]-projection.y)/projection.scale;}
      const x=pt.x*w,y=pt.y*h,size=pt.height*h;
      let tx=x+15,ty=y;
      g.strokeStyle="#13212c";
      g.fillStyle=a.color;
      if(a.figure){
        const pose=data.poses[a.walk?Math.floor(f*24/(a.cadence||24))%24:24],cy=y-size/2;
        g.beginPath();g.arc(x,cy+pose.head*size,Math.max(3,.065*size),0,Math.PI*2);
        g.fill();g.lineWidth=2;g.stroke();
        for(const [j,base] of pose.lines.entries()){
          const line=armLine(a,j,f,base);
          g.beginPath();
          line.forEach(([u,v],i)=>i?g.lineTo(x+size*u,cy+size*v):g.moveTo(x+size*u,cy+size*v));
          g.strokeStyle="#13212c";g.lineWidth=Math.max(3,size*.034)+3;g.stroke();
          g.strokeStyle=a.color;g.lineWidth-=3;g.stroke();
        }
        tx=x-g.measureText(a.name).width/2;ty=cy-10;
      }else if(grip&&a.canopy){
        const radius=a.span*h*.5/projection.scale,sx=Math.sin(grip[2]),sy=Math.cos(grip[2]);
        const cx=x+sx*radius*1.35,cy=y-sy*radius*1.35;
        g.strokeStyle=a.color;g.lineWidth=6;g.beginPath();
        for(let i=-12;i<=12;i++){
          const u=i/12;
          g.lineTo(cx+radius*(u*sy-.4*u*u*sx),cy+radius*(u*sx+.4*u*u*sy));
        }
        g.moveTo(x,y);g.lineTo(cx,cy);g.stroke();
        g.beginPath();g.arc(x,y,8,0,Math.PI*2);g.fill();
        tx=cx-radius;ty=cy<font+30?y+font*2:cy-18;
      }else if(a.tilt&&!grip){
        const radius=Math.min(.24*w,h*a.height*.45),angle=a.tilt*t*.38;
        g.strokeStyle=a.color;g.lineWidth=6;
        g.beginPath();g.moveTo(x-radius,y-radius*angle);
        g.quadraticCurveTo(x,y-radius*.76,x+radius,y+radius*angle);
        g.moveTo(x,y-radius*.38);g.lineTo(x-radius*angle,y+radius*.59);g.stroke();
        tx=x-radius;ty=y-radius*.5-26;
      }else{
        g.beginPath();g.arc(x,y,9,0,Math.PI*2);g.fill();g.lineWidth=2;g.stroke();
      }
      const width=g.measureText(a.name).width;
      tx=Math.max(10,Math.min(w-width-10,tx));
      ty=Math.max(font+12,Math.min(h-15,ty));
      for(let i=0;i<labels.length;i++){
        if(!labels.some(l=>Math.abs(ty-l.y)<font+8&&tx<l.x+l.width&&tx+width>l.x))break;
        ty=ty>font*2+20?ty-font-10:ty+font+10;
      }
      labels.push({x:tx,y:ty,width});
      g.strokeStyle="#101921";g.lineWidth=5;g.strokeText(a.name,tx,ty);g.fillText(a.name,tx,ty);
    }
    if(diagram&&!show){
      g.font=font+"px system-ui";
      if(!r.plate&&!r.actors.length){
        g.textAlign="center";g.fillStyle="#ffe1a0";g.fillText(r.title||r.id,w/2,h*.45,w-40);
        g.fillStyle="#d3d9df";g.fillText("Detail awaiting artwork",w/2,h*.5);g.textAlign="left";
      }
      const lines=[""];
      for(const word of (r.action||r.title||r.id).split(/\s+/)){
        if(g.measureText(lines.at(-1)+" "+word).width>w-56)lines.push("");
        lines[lines.length-1]=(lines.at(-1)+" "+word).trim();
      }
      if(lines.length>4)lines[3]+="…";
      const top=h-26-Math.min(4,lines.length)*(font+6);
      g.fillStyle="#060c14d3";g.fillRect(0,top,w,h-top);
      g.fillStyle="#fff";lines.slice(0,4).forEach((line,i)=>g.fillText(line,20,top+font+10+i*(font+6)));
    }
  }
  const fade=fadeAt(r,f);
  if(fade){g.globalAlpha=fade.alpha;g.fillStyle=fade.color;g.fillRect(0,0,w,h);}
  g.restore();
}
