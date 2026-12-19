// These two helpers are serialized into a self-contained AnimCode scene.
// The current frame and authored keys fully determine the pose even after a seek.
export function fingerPose(points,degrees,rotate){
  const {wrist,tip}=points;
  if(!wrist||!tip)return {end:tip,angle:0};
  const joint=points.knuckle||wrist.map((v,i)=>v+.64*(tip[i]-v));
  const len=Math.hypot(joint[0]-tip[0],joint[1]-tip[1]);
  const angle=len>1?degrees*Math.PI/180:0;
  const end=rotate(tip,joint,angle);
  const ax=(end[0]-joint[0])/Math.max(1,len),ay=(end[1]-joint[1])/Math.max(1,len);
  return {end,joint,len,angle,ax,ay,c:Math.cos(angle),s:Math.sin(angle)};
}

export function livingPose(layer,actor,index,points,sample,rotate,w,h,image,k,X,Y,d,contacts){
  const life=sample("life")/100,wind=sample("wind")/100;
  const phase=index*2.7,rad=Math.PI/180;
  const finger=fingerPose(points,sample("curl"),rotate);
  const matrix=ctx.getTransform();
  const project=([x,y])=>{
    const ox=W/2+(x/w-.5)*image.width*k,oy=H/2+(y/h-.5)*image.height*k;
    return [(ox*matrix.a+oy*matrix.c+matrix.e)*W/ctx.canvas.width,
            (ox*matrix.b+oy*matrix.d+matrix.f)*H/ctx.canvas.height];
  };
  const origin=project([X,Y]);
  const eyeDistance=Math.max(1,Math.hypot(...project([X+d,Y]).map((v,i)=>v-origin[i])));
  let tracking=life;
  let dx=sample("gazeX")*.01,dy=sample("gazeY")*.01;
  function look(target,weight){
    const x=target[0]-origin[0],y=target[1]-origin[1];
    const len=Math.max(eyeDistance*1.35,Math.hypot(x,y));
    tracking=Math.max(tracking,weight);
    dx=mix(dx,x/len,weight);dy=mix(dy,y/len,weight);
  }
  if(sample("follow")){
    const wing=layers.find(l=>l.kind==="butterfly"&&l.visible);
    if(wing){
      const keys=wing.keys,i=keys.findIndex(row=>row[0]>=100*u);
      const a=i<0?keys.at(-1):keys[Math.max(0,i-1)],b=i<0?a:keys[i];
      const p=a===b?0:ease((100*u-a[0])/(b[0]-a[0]));
      const [,x,y,size,,opacity]=a.map((v,j)=>mix(v,b[j],p));
      const targets=new Map(contacts);
      // A linked hand may be later in the drawing order than the eyes.
      const owner=layer.actors.find(o=>o.name===wing.link?.name);
      if(owner?.pins.tip&&owner.pins.elbow&&owner.pins.wrist){
        const pins=Object.fromEntries(Object.entries(owner.pins).map(([name,[x,y]])=>[name,[x*w/100,y*h/100]]));
        const value=name=>{
          const keys=owner.tracks[name];
          if(!keys?.length)return 0;
          const i=keys.findIndex(r=>r[0]>=u*100);
          if(i<0)return keys.at(-1)[1];
          if(i===0)return keys[0][1];
          const [l,v]=keys[i-1],[r,z]=keys[i];
          return mix(v,z,ease((u*100-l)/(r-l)));
        };
        const end=fingerPose(pins,value("curl"),rotate).end;
        targets.set(owner.name,project(rotate(rotate(end,pins.wrist,value("wrist")*rad),pins.elbow,value("bend")*rad)));
      }
      const target=land(wing,targets,x,y,size,0);
      look(target,sample("follow")*.01*Math.min(1,opacity/20,size/10));
    }
  }
  if(sample("partner")){
    let nearest,dist=Infinity;
    for(const other of layer.actors){
      if(other===actor)continue;
      const {left,right}=other.pins;
      const target=project([(left[0]+right[0])*w/200,(left[1]+right[1])*h/200]);
      const length=Math.hypot(target[0]-origin[0],target[1]-origin[1]);
      if(length<dist){dist=length;nearest=target;}
    }
    if(nearest)look(nearest,sample("partner")*.01);
  }
  // An eye dart takes roughly 70 ms. The head and fabric respond more slowly.
  const tick=t*1.31+index*.47,j=Math.floor(tick);
  const dart=seed=>mix(rand(seed+13*j),rand(seed+13*(j+1)),ease((tick-j)*11))-.5;
  const cycle=t*(1.72+index*.09)+phase+.16*Math.sin(.82*t+phase);
  const inhale=Math.sin(cycle)-.17*Math.sin(2*cycle);
  const reaction=delay=>sample("tilt",100*(u-delay*fps/Math.max(1,frames-1)));
  const air=delay=>Math.sin(3.1*(t-delay))+.32*Math.sin(7.2*(t-delay)+.4);
  const lag=(reaction(.03)-reaction(.21))*.016;
  const pulse=(t+index*1.02+.48)%(3.47+index*.12);
  return {finger,life,tracking,
    gazeX:Math.max(-1,Math.min(1,dx+life*.25*dart(39)))*(.053+.015*tracking),
    gazeY:Math.max(-1,Math.min(1,dy+life*.18*dart(98)))*(.032+.014*tracking),
    squint:sample("squint")*.0036+life*.09*sample("smile")/100,
    brow:sample("brow")*.00106+life*.014*Math.sin(t*2.4+phase),
    breath:life*.034*inhale,tilt:life*(.65*inhale+.89*dx),
    nod:life*(.028*inhale+.047*dy),
    blink:actor.tracks.blink?.length?0:Math.min(1,life*3)*ease((.119-Math.abs(pulse-2.53))/.087),
    braid:wind*(.085*air(.18)-lag),ribbon:wind*(.11*air(.27)-lag*.8),
    cloth:wind*(.056*air(.38)+.021*inhale)};
}

// Preserve the original source for older saved compositions. Only rigs with
// Living Characters tracks opt into the additional joint and expression passes.
export function livingSource(source){
  function hook(before,after){
    if(!source.includes(before))throw Error("Check the character rig · "+before);
    source=source.replace(before,()=>after);
  }
  hook("const phase=index*2.7;",`const life=livingPose(layer,actor,index,points,sample,rotate,w,h,image,k,X,Y,d,contacts);
    const {finger}=life,ribbon=points.ribbon;
    const phase=index*2.7;`);
  hook("const breath=Math.sin","const breath=life.breath+Math.sin");
  hook('const angle=sample("tilt")','const angle=(life.tilt+sample("tilt"))');
  hook('const nod=sample("nod")','const nod=life.nod+sample("nod")');
  hook('const gazeX=sample("gazeX")*.00053,gazeY=sample("gazeY")*.00032;', 'const {gazeX,gazeY}=life;');
  hook("const blink=Math.max(0,", "const blink=Math.max(life.blink,");
  hook("const extra=[hair,cloth]","const extra=[hair,cloth,ribbon]");
  hook("const iris=fall(q*q+r*r*2.85,.012,.066);",`const iris=mix(fall(q*q+r*r*2.85,.012,.066),fall(q*q+r*r*3.1,.008,.052),life.tracking);
          const lid=fall(q*q+r*r*2.8,.019,.082);
          yy+=d*(r*life.squint*lid+life.brow*fall(q*q*.66+(r+.24)**2*2,.011,.062));
          if(smile>0)yy+=d*life.life*smile*.34*fall(q*q+(r-.28)**2,.01,.095)*smooth((r-.048)/.12);`);
  hook("if(xx!==x||yy!==y)",`// Delayed secondary motion survives the head rotation and fades near the roots.
      if(life.braid||life.ribbon||life.cloth){
        const safe=smooth((dx*dx+dy*dy-.53)/.6);
        if(hair){
          const a=(x-hair[0])/d,b=(y-hair[1])/d;
          xx-=safe*life.braid*d*fall(a*a+b*b*.66,.028,.53);
        }
        if(ribbon){
          const a=(x-ribbon[0])/d,b=(y-ribbon[1])/d;
          const weight=safe*life.ribbon*d*fall(a*a+b*b*.8,.02,.47);
          xx-=weight;yy+=a*weight*.52;
        }
        if(cloth){
          const a=(x-cloth[0])/d,b=(y-cloth[1])/d;
          xx-=life.cloth*d*fall(a*a*.8+b*b*.55,.08,1.3);
        }
      }
      if(xx!==x||yy!==y)`);
  hook("rotate(rotate(tip,wrist,turn)", "rotate(rotate(finger.end,wrist,turn)");
  hook("(!bend&&!turn)", "(!bend&&!turn&&!finger.angle)");
  hook("const lx=wx+", "let lx=wx+");
  hook("const t0=Math.min(len",`if(finger.angle){
          // Undo the local finger rotation after the forearm and wrist.
          const fx=lx+wrist[0]-finger.joint[0],fy=ly+wrist[1]-finger.joint[1];
          const alongFinger=(fx*finger.ax+fy*finger.ay)/finger.len;
          const cross=(fx*finger.ay-fy*finger.ax)/finger.len;
          const weight=smooth((alongFinger+.12)/.5)*fall(cross*cross,.13,.61)*fall(alongFinger,1.14,1.61);
          lx+=weight*(fx*(finger.c-1)+fy*finger.s);
          ly+=weight*(fy*(finger.c-1)-fx*finger.s);
        }
        const t0=Math.min(len`);
  return source;
}
