// These pure functions also run in the isolated scene worker and the rig editor.
// Preserve the bend side of the calibrated limb and project goals to the reach annulus.
export function solveChain(a,b,c,origin,goal,side=1){
  const len=(v,w)=>Math.hypot(w[0]-v[0],w[1]-v[1]);
  const l=len(a,b),r=len(b,c);
  if(l<1e-6||r<1e-6)return null;
  const raw=len(origin,goal),gap=Math.min(l+r,Math.max(Math.abs(l-r),raw,1e-7));
  const ux=raw>1e-7?(goal[0]-origin[0])/raw:(b[0]-a[0])/l;
  const uy=raw>1e-7?(goal[1]-origin[1])/raw:(b[1]-a[1])/l;
  const sign=Math.sign((c[0]-a[0])*(b[1]-a[1])-(c[1]-a[1])*(b[0]-a[0]))||side;
  const along=(l*l-r*r+gap*gap)/(2*gap),across=sign*Math.sqrt(Math.max(0,l*l-along*along));
  return {joint:[origin[0]+ux*along-uy*across,origin[1]+uy*along+ux*across],
    end:[origin[0]+gap*ux,origin[1]+gap*uy],limited:Math.abs(raw-gap)>1e-4};
}

export function bodyPose(actor,w,h,u,seconds){
  const p=Object.fromEntries(Object.entries(actor.pins).map(([k,[x,y]])=>[k,[x*w/100,y*h/100]]));
  const bones=[],limits=[],hands={};
  const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
  const angle=(a,b)=>Math.atan2(b[1]-a[1],b[0]-a[0]);
  const add=([x,y],dx,dy)=>[x+dx,y+dy];
  const move=([x,y],[a,b],[tx,ty],theta)=>[tx+(x-a)*Math.cos(theta)-(y-b)*Math.sin(theta),ty+(x-a)*Math.sin(theta)+(y-b)*Math.cos(theta)];
  const value=(prop,base=0)=>{
    const keys=actor.tracks[prop];
    if(!keys?.length)return base;
    const i=keys.findIndex(k=>k[0]>=100*u);
    if(i<=0)return keys[i===0?0:keys.length-1][1];
    const [s,a]=keys[i-1],[e,b]=keys[i],v=(100*u-s)/(e-s);
    return a+(b-a)*v*v*(3-2*v);
  };
  // Integrate smoothstep speed analytically. Scrubbing cannot reset the gait.
  function phase(){
    const keys=actor.tracks.pace;
    if(!keys?.length)return seconds*52/60;
    let sum=u*keys[0][1];
    for(let i=1;i<keys.length;i++){
      const [s,a]=keys[i-1],[e,b]=keys[i],dt=(e-s)/100;
      if(u<=s/100||dt<=0)continue;
      const v=Math.min(1,(u-s/100)/dt);
      sum+=(b-a)*(dt*v**3*(1-.5*v)+Math.max(0,u-e/100));
    }
    return u>0?sum*seconds/u/60:0;
  }
  const both=["root","neck","hip","knee","ankle","hipb","kneeb","ankleb"].every(k=>p[k]);
  const walking=both?value("walk")*.01:0,phi=phase()*Math.PI*2;
  const sway=Math.sin(phi)*walking,lift=Math.sin(phi)**2*walking;
  const scale=dist(p.left,p.right),torso=p.root&&p.neck?dist(p.root,p.neck):0;
  const root=torso?add(p.root,torso*(value("shift")*.01+.044*sway),torso*(-value("rise")*.01+.018*lift)):null;
  const lean=(value("lean")-1.6*sway)*Math.PI/180;
  const body=v=>root?move(v,p.root,root,lean):v;
  function bone(name,a,b,A,B,radius,priority=1){
    if(dist(a,b)<.01||dist(A,B)<.01)return;
    bones.push({name,a,b,A,B,radius:Math.max(radius,2),priority});
  }
  const face=[(p.left[0]+p.right[0])/2,(p.left[1]+p.right[1])/2];
  if(torso){
    bone("spine",p.root,p.neck,root,body(p.neck),Math.max(torso*.48,scale*1.52));
    for(const q of [p.shoulder,p.shoulderb])if(q)bone("collar",p.neck,q,body(p.neck),body(q),torso*.29);
    bone("head",p.neck,face,body(p.neck),body(face),scale*1.42,14);
    bone("crown",face,add(face,0,-scale),body(face),body(add(face,0,-scale)),scale*1.39,12);
  }
  for(const limb of ["arm","leg"])for(const suffix of ["","b"]){
    const arm=limb==="arm",name=limb+suffix,sign=suffix?-1:1;
    const [a,b,rest]=(arm?["shoulder","elbow","wrist"]:["hip","knee","ankle"]).map(k=>p[k+suffix]);
    if(!a||!b||!rest)continue;
    const flex=arm&&!suffix&&p.tip?value("bend")*Math.PI/180:0;
    const c=move(rest,b,b,flex),length=dist(a,b)+dist(b,c);
    const origin=arm?body(a):root?add(a,root[0]-p.root[0],root[1]-p.root[1]):a;
    const swing=sign*sway;
    const step=Math.max(0,sign*Math.sin(phi))**2*walking;
    const dx=value(name+"x")*.01+(arm?.061*swing:.014*step*sign);
    const dy=value(name+"y")*.01-(arm?.017*Math.abs(swing):.11*step);
    const goal=add(c,length*dx,length*dy);
    // In a frontal gait the knee and elbow travel towards the lens. Project
    // shortened segments onto the image plane rather than forcing a sideways hinge.
    const frontal=walking&&Math.abs(Math.sin(angle(a,b)-angle(b,c)))<.43;
    const solve=solveChain(a,b,c,origin,goal,sign);
    if(!solve)continue;
    const {end,limited}=solve;
    if(limited)limits.push(name);
    let joint=solve.joint;
    if(frontal){
      const frac=dist(a,b)/length;
      const projected=add(b,(origin[0]-a[0])*(1-frac)+(end[0]-c[0])*frac+length*.013*sign*step,
        (origin[1]-a[1])*(1-frac)+(end[1]-c[1])*frac);
      const blend=Math.min(1,walking*5);
      joint=joint.map((v,i)=>v+(projected[i]-v)*blend);
    }
    const width=Math.max(scale*(arm?.63:.9),length*(arm?.145:.139));
    bone(name,a,b,origin,joint,width);
    bone(name,b,c,joint,end,width*.92);
    const delta=angle(joint,end)-angle(b,c);
    const turn=Math.atan2(Math.sin(delta),Math.cos(delta))*.22;
    // Compensate forearm rotation at the wrist. Keep boot soles level.
    const tip=arm&&!suffix&&p.tip?move(move(p.tip,rest,rest,value("wrist")*Math.PI/180),b,b,flex)
      :add(c,arm?(c[0]-b[0])*.37:0,arm?(c[1]-b[1])*.37:length*.085);
    const map=v=>move(v,c,end,arm?turn:0);
    bone(name+" end",c,tip,end,map(tip),Math.max(width,dist(tip,c)*.98,arm?0:scale*1.34),8);
    if(arm)hands[name]=map;
  }
  return {bones,limits,body,hands};
}

// Bind the articulated segments on a regular grid, then interpolate inverse
// displacements for each pixel. This avoids cracks along shared limb edges.
export function skinBody(plate,image,k,layer,contacts,anchors){
  const w=plate.width,h=plate.height,m=ctx.getTransform(),bones=[];
  const toPlate=([x,y])=>{
    const ax=x*ctx.canvas.width/W-m.e,ay=y*ctx.canvas.height/H-m.f,det=m.a*m.d-m.b*m.c;
    return [w*(.5+((ax*m.d-ay*m.c)/det-W/2)/(image.width*k)),h*(.5+((ay*m.a-ax*m.b)/det-H/2)/(image.height*k))];
  };
  const project=([x,y])=>{
    const a=W/2+(x/w-.5)*image.width*k,b=H/2+(y/h-.5)*image.height*k;
    return [(m.a*a+m.c*b+m.e)*W/ctx.canvas.width,(m.b*a+m.d*b+m.f)*H/ctx.canvas.height];
  };
  for(const actor of layer.actors){
    const pose=bodyPose(actor,w,h,u,t);
    bones.push(...pose.bones);
    const hand=contacts.get(actor.name);
    if(hand&&pose.hands.arm)contacts.set(actor.name,project(pose.hands.arm(toPlate(hand))));
    if(anchors){
      const name="face "+actor.name,eye=anchors.get(name);
      if(eye){
        const [x,y]=project(pose.body(toPlate([eye[0]*W,eye[1]*H])));
        captureAnchor(name,x/W,y/H);
      }
      if(hand){
        const [x,y]=contacts.get(actor.name);
        captureAnchor("hand "+actor.name,x/W,y/H);
      }
    }
  }
  if(!bones.length)return plate;
  const step=Math.max(2,Math.round(Math.max(w,h)/320)),cols=Math.ceil(w/step)+1,rows=Math.ceil(h/step)+1;
  const n=cols*rows,dx=new Float32Array(n),dy=new Float32Array(n),sum=new Float32Array(n),coverage=new Float32Array(n);
  for(const {a,b,A,B,radius,priority} of bones){
    const ex=B[0]-A[0],ey=B[1]-A[1],ox=b[0]-a[0],oy=b[1]-a[1];
    const len2=ex*ex+ey*ey,inv=1/Math.sqrt(len2*(ox*ox+oy*oy));
    const pad=radius*1.72;
    const minX=Math.max(0,Math.floor((Math.min(A[0],B[0])-pad)/step)),maxX=Math.min(cols-1,Math.ceil((Math.max(A[0],B[0])+pad)/step));
    const minY=Math.max(0,Math.floor((Math.min(A[1],B[1])-pad)/step)),maxY=Math.min(rows-1,Math.ceil((Math.max(A[1],B[1])+pad)/step));
    for(let j=minY;j<=maxY;j++)for(let i=minX;i<=maxX;i++){
      const x=i*step,y=j*step,rx=x-A[0],ry=y-A[1];
      const q=(rx*ex+ry*ey)/len2,side=(ry*ex-rx*ey)*inv;
      const end=Math.min(1,Math.max(0,q));
      const d=((rx-ex*end)**2+(ry-ey*end)**2)/(radius*radius);
      if(d>2.95)continue;
      const fade=Math.min(1,Math.max(0,(2.95-d)/2.39)),alpha=fade*fade*(3-2*fade);
      const weight=priority*alpha/((.26+d)**2),v=j*cols+i;
      dx[v]+=(a[0]+ox*q-oy*side-x)*weight;
      dy[v]+=(a[1]+oy*q+ox*side-y)*weight;
      sum[v]+=weight;coverage[v]=Math.max(coverage[v],alpha);
    }
  }
  for(let i=0;i<n;i++)if(sum[i]){
    dx[i]*=coverage[i]/sum[i];dy[i]*=coverage[i]/sum[i];
  }
  const g=plate.getContext("2d"),src=g.getImageData(0,0,w,h).data;
  const result=images.characterCache.get(image).frame,dst=result.data;
  dst.set(src);
  for(let y=0;y<h;y++){
    const j=Math.floor(y/step),v=y/step-j;
    for(let i=0;i<cols-1;i++){
      const a=i+cols*j,b=a+cols;
      if(!(sum[a]||sum[b]||sum[a+1]||sum[b+1]))continue;
      const left=dx[a]+(dx[b]-dx[a])*v,top=dy[a]+(dy[b]-dy[a])*v;
      const sx=(dx[a+1]+(dx[b+1]-dx[a+1])*v-left)/step,sy=(dy[a+1]+(dy[b+1]-dy[a+1])*v-top)/step;
      for(let x=i*step;x<Math.min(w,(i+1)*step);x++){
        const xx=Math.max(0,Math.min(w-1.00001,x+left+sx*(x-i*step)));
        const yy=Math.max(0,Math.min(h-1.00001,y+top+sy*(x-i*step)));
        const l=xx|0,r=yy|0,fx=xx-l,fy=yy-r,idx=4*(l+w*r),out=4*(x+y*w),below=idx+w*4;
        for(let c=0;c<4;c++)dst[out+c]=((1-fx)*src[idx+c]+fx*src[idx+4+c])*(1-fy)+((1-fx)*src[below+c]+fx*src[below+4+c])*fy;
      }
    }
  }
  g.putImageData(result,0,0);
  return plate;
}
