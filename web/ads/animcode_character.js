// This function is embedded in the exported scene. It reads no external state.
// Inverse skinning keeps facial proportions and arm segment lengths independent of resolution.
export function performArt(layer,image,k,contacts){
  const high=ctx.canvas.width===W;
  const reduction=Math.min(1,(high?2048:960)/Math.max(image.width,image.height));
  const w=Math.max(2,Math.round(image.width*reduction)),h=Math.max(2,Math.round(image.height*reduction));
  const cache=images.characterCache??=new Map();
  if(!cache.has(image)){
    const plate=new OffscreenCanvas(w,h),g=plate.getContext("2d",{willReadFrequently:true});
    g.drawImage(image,0,0,w,h);
    cache.set(image,{plate,g,base:g.getImageData(0,0,w,h),frame:g.createImageData(w,h)});
  }
  const {plate,g,base,frame:out}=cache.get(image),src=base.data,dst=out.data;
  dst.set(src);
  const eyelids=[];
  function pixel(x,y,at){
    x=Math.min(w-1.001,Math.max(0,x));y=Math.min(h-1.001,Math.max(0,y));
    const a=x|0,b=y|0,n=(a+b*w)*4,m=n+4*w,rx=x-a,ry=y-b;
    for(let i=0;i<4;i++){
      dst[at+i]=(src[n+i]*(1-rx)+src[n+4+i]*rx)*(1-ry)+(src[m+i]*(1-rx)+src[m+4+i]*rx)*ry;
    }
  }
  const smooth=v=>v<0?0:v>1?1:v*v*(3-2*v);
  const fall=(r,inner,outer)=>smooth((outer-r)/(outer-inner));
  const rotate=([x,y],[a,b],angle)=>[a+(x-a)*Math.cos(angle)-(y-b)*Math.sin(angle),b+(y-b)*Math.cos(angle)+(x-a)*Math.sin(angle)];
  for(const [index,actor] of layer.actors.entries()){
    const points=Object.fromEntries(Object.entries(actor.pins).map(([name,[x,y]])=>[name,[w*x/100,h*y/100]]));
    const {left,right,mouth,hair,cloth,elbow,wrist,tip}=points;
    if(!left||!right)continue;
    const d=Math.hypot(right[0]-left[0],right[1]-left[1]);
    if(d<3)continue;
    const X=(right[0]+left[0])/2,Y=(right[1]+left[1])/2;
    const sample=(name,at=u*100)=>{
      const keys=actor.tracks[name];
      if(!keys?.length)return 0;
      const i=keys.findIndex(x=>x[0]>=at);
      if(i<0)return keys.at(-1)[1];
      if(!i)return keys[0][1];
      const [a,v]=keys[i-1],[b,z]=keys[i];
      return mix(v,z,smooth((at-a)/(b-a)));
    };
    const phase=index*2.7;
    const breath=Math.sin(t*1.94+phase)*sample("breath")*.00078;
    const breeze=(delay)=>Math.sin(3.2*(t-delay)+phase)+.36*Math.sin(5.3*(t-delay)-phase);
    const hairShift=sample("hair")*.00086*breeze(.13)-.009*(sample("tilt")-sample("tilt",u*100-3));
    const clothShift=sample("cloth")*.00093*breeze(.25);
    const angle=sample("tilt")*Math.PI/180,cs=Math.cos(angle),sn=Math.sin(angle);
    const nod=sample("nod")*.0018,smile=sample("smile")*.001;
    const gazeX=sample("gazeX")*.00053,gazeY=sample("gazeY")*.00032;
    const breathY=-breath*.52,px=X,py=Y+.46*d;
    const shiftY=(nod+breathY)*d;
    const blink=Math.max(0,...(actor.tracks.blink||[]).map(([when,amount])=>{
      const delta=(u-when/100)*(frames-1)/fps;
      return amount/100*fall(Math.abs(delta),.022,delta<0?.089:.126);
    }));
    // A neck joint carries the head. Eye and expression weights are evaluated in head space.
    const extra=[hair,cloth].filter(Boolean);
    const x0=Math.max(0,Math.floor(Math.min(X-2.85*d,...extra.map(a=>a[0]-1.5*d))));
    const x1=Math.min(w,Math.ceil(Math.max(X+2.85*d,...extra.map(a=>a[0]+1.5*d))));
    const y0=Math.max(0,Math.floor(Math.min(Y-3.1*d,...extra.map(a=>a[1]-1.5*d))));
    const y1=Math.min(h,Math.ceil(Math.max(Y+5.7*d,...extra.map(a=>a[1]+1.5*d))));
    for(let y=y0;y<y1;y++)for(let x=x0;x<x1;x++){
      const dx=(x-X)/d,dy=(y-Y)/d;
      const body=fall(dx*dx*.17+(dy-2.55)**2*.128,.07,1);
      const head=fall(dx*dx*.234+(dy+.27)**2*.19,.49,1)*smooth((dy+2.08)/.55);
      let xx=x,yy=y;
      if(body){yy+=body*d*breath;xx-=body*breath*(x-X)*.42;}
      if(hair){
        const tx=(x-hair[0])/d,ty=(y-hair[1])/d;
        xx-=hairShift*d*fall(tx*tx+ty*ty*.79,.04,.62);
      }
      if(cloth){
        const tx=(x-cloth[0])/d,ty=(y-cloth[1])/d;
        xx-=clothShift*d*fall(tx*tx+ty*ty*.78,.02,1.3);
      }
      if(head){
        const a=x-px,b=y-py-shiftY;
        xx+=head*(a*cs+b*sn+px-xx);
        yy+=head*(b*cs-a*sn+py-yy);
        if(mouth&&smile){
          const q=(xx-mouth[0])/d,r=(yy-mouth[1])/d;
          const weight=fall(q*q+r*r*1.55,.09,.38)*smile;
          yy+=weight*d*Math.min(1,Math.abs(q)*3.5)**2;
          xx-=weight*d*q*.98;
        }
        const eye=xx<X?left:right;
        const q=(xx-eye[0])/d,r=(yy-eye[1])/d;
        if(Math.abs(q)<.38&&Math.abs(r)<.43){
          const iris=fall(q*q+r*r*2.85,.012,.066);
          xx-=d*gazeX*iris;
          yy-=d*(gazeY*iris+.19*smile*fall(q*q+(r+.26)**2*2,.012,.1));
        }
      }
      if(xx!==x||yy!==y)pixel(xx,yy,(y*w+x)*4);
    }
    if(blink>.005)eyelids.push(()=>{
      g.save();g.translate(px,py+shiftY);g.rotate(angle);g.translate(-px,-py);
      for(const [ex,ey] of [left,right]){
        const sampleSkin=(xx,yy)=>{
          const o=4*(Math.min(w-1,Math.max(0,Math.round(ex+xx*d)))+Math.min(h-1,Math.max(0,Math.round(ey+yy*d)))*w);
          return "rgb("+src[o]+","+src[o+1]+","+src[o+2]+")";
        };
        g.save();g.translate(ex,ey);g.scale(d,d);
        const grad=g.createLinearGradient(0,-.17,0,.15);
        grad.addColorStop(0,sampleSkin(.02,-.16));grad.addColorStop(.8,sampleSkin(0,.165));grad.addColorStop(1,sampleSkin(.08,.14));
        g.fillStyle=grad;g.globalAlpha=Math.min(1,blink*2.4);
        const line=-.19+.371*blink;
        g.beginPath();g.moveTo(-.288,.018);g.bezierCurveTo(-.19,-.215,.2,-.215,.288,.012);
        g.quadraticCurveTo(0,line+.10*blink,-.264,0);g.fill();
        g.strokeStyle="#331f20";g.lineWidth=.039;g.lineCap="round";
        g.beginPath();g.moveTo(-.24,-.01);g.quadraticCurveTo(0,line,.24,-.01);g.stroke();
        g.restore();
      }
      g.restore();
    });
    if(elbow&&wrist&&tip){
      const bend=sample("bend")*Math.PI/180,turn=sample("wrist")*Math.PI/180;
      // Child joint inherits its parent's motion. The fingertip is also a world-space contact.
      const end=rotate(rotate(tip,wrist,turn),elbow,bend);
      const m=ctx.getTransform(),ox=W/2+(end[0]/w-.5)*image.width*k,oy=H/2+(end[1]/h-.5)*image.height*k;
      contacts.set(actor.name,[(ox*m.a+oy*m.c+m.e)*W/ctx.canvas.width,(ox*m.b+oy*m.d+m.f)*H/ctx.canvas.height]);
      const len=Math.hypot(wrist[0]-elbow[0],wrist[1]-elbow[1]);
      const hand=Math.hypot(tip[0]-wrist[0],tip[1]-wrist[1]);
      if(len<2||hand<2||(!bend&&!turn))continue;
      const r=Math.max(hand*.98,d*.92),pad=1.6*r+len*.35;
      const minX=Math.max(0,Math.floor(Math.min(elbow[0],wrist[0],tip[0])-pad));
      const maxX=Math.min(w,Math.ceil(Math.max(elbow[0],wrist[0],tip[0])+pad));
      const minY=Math.max(0,Math.floor(Math.min(elbow[1],wrist[1],tip[1])-pad));
      const maxY=Math.min(h,Math.ceil(Math.max(elbow[1],wrist[1],tip[1])+pad));
      const c=Math.cos(bend),s=Math.sin(bend),ct=Math.cos(turn),st=Math.sin(turn);
      const ax=(wrist[0]-elbow[0])/len,ay=(wrist[1]-elbow[1])/len;
      const hx=(tip[0]-wrist[0])/hand,hy=(tip[1]-wrist[1])/hand;
      for(let y=minY;y<maxY;y++)for(let x=minX;x<maxX;x++){
        const a=x-elbow[0],b=y-elbow[1],foreX=a*c+b*s,foreY=b*c-a*s;
        const wx=foreX+elbow[0]-wrist[0],wy=foreY+elbow[1]-wrist[1];
        const along=foreX*ax+foreY*ay;
        const handWeight=smooth(.52+(wx*hx+wy*hy)/(.45*hand));
        const lx=wx+handWeight*(wx*(ct-1)+wy*st),ly=wy+handWeight*(wy*(ct-1)-wx*st);
        const t0=Math.min(len,Math.max(0,along)),t1=Math.min(hand,Math.max(0,lx*hx+ly*hy));
        const dist=Math.min((foreX-t0*ax)**2+(foreY-t0*ay)**2,(lx-t1*hx)**2+(ly-t1*hy)**2);
        const amount=fall(dist/(r*r),.39,2.4)*smooth(.52+along/(len*.86));
        if(amount)pixel(x+(lx+wrist[0]-x)*amount,y+(ly+wrist[1]-y)*amount,(y*w+x)*4);
      }
    }
  }
  g.putImageData(out,0,0);
  for(const draw of eyelids)draw();
  return plate;
}

export function land(layer,contacts,x,y,size,beat){
  let a=W*x/100,b=H*y/100,grip=0;
  if(layer.link&&contacts.has(layer.link.name)){
    const {name,start,end}=layer.link,[tx,ty]=contacts.get(name);
    grip=key(u*100,start-19,start)*key(u*100,end,end+10,1,0);
    if(u*100<start)b-=H*.105*Math.sin(Math.PI*grip);
    a=mix(a,tx,grip);
    b=mix(b,ty-Math.min(W,H)*size*.0001,grip);
  }
  return [a,b,1-grip];
}
