import {jointPose} from "./animcode_joints.js";

// The same rest lattice, binding and deformation run in the editor and export worker.
// Keep a small margin around opaque texels for the expression and wrist passes.
export function makeSurface(w,h,rgba,detail){
  const step=Math.max(2,Math.round(Math.max(w,h)/[96,144,208][detail-1]));
  const cols=Math.ceil(w/step),rows=Math.ceil(h/step);
  const cells=new Uint8Array(cols*rows);
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    if(rgba[(y*w+x)*4+3])cells[Math.floor(y/step)*cols+Math.floor(x/step)]=1;
  }
  const pad=Math.ceil(.04*Math.max(w,h)/step);
  const grid=new Int32Array((cols+1)*(rows+1)).fill(-1),xy=[],faces=[],edges=[];
  function vertex(x,y){
    const id=y*(cols+1)+x;
    if(grid[id]<0){grid[id]=xy.length;xy.push(x*step,y*step);}
    return grid[id];
  }
  for(let y=0;y<rows;y++)for(let x=0;x<cols;x++){
    if(cells[y*cols+x]!==1)continue;
    for(let j=Math.max(0,y-pad);j<=Math.min(y+pad,rows-1);j++){
      const lo=j*cols+Math.max(0,x-pad),hi=j*cols+Math.min(cols,x+pad+1);
      for(let i=lo;i<hi;i++)if(!cells[i])cells[i]=2;
    }
  }
  for(let y=0;y<rows;y++)for(let x=0;x<cols;x++){
    if(!cells[y*cols+x])continue;
    const a=vertex(x,y),b=vertex(x+1,y),c=vertex(x,y+1),d=vertex(x+1,y+1);
    faces.push(a,b,d,a,d,c);
    edges.push(a,b,step,a,c,step,a,d,step*Math.SQRT2,b,c,step*Math.SQRT2);
  }
  return {rest:new Float32Array(xy),pos:new Float32Array(xy.length),faces:new Uint32Array(faces),
    edges:new Float32Array(edges),step,w,h};
}

export function surfaceBones(pose,part){
  const upper=pose.bones.find(b=>b.name==="arm");
  return pose.bones.filter(b=>{
    const lower=(b.name==="arm"&&b!==upper)||b.name==="arm end";
    if(part==="torso"&&b===upper)b.priority=3;
    return part==="arm"?lower:part==="torso"?!lower:true;
  });
}

// Rotate and scale the vertices around the projected axes of the nearby bones.
// Blend in source space so weights stay attached to the same part throughout a bend.
export function poseSurface(mesh,bones,actor,part,time,seconds){
  const {rest,pos,edges,w,h}=mesh;
  const {blend,shape,fabric}=actor.mesh;
  const transforms=[];
  for(const {a,b,A,B,radius,priority,name} of bones){
    const x=b[0]-a[0],y=b[1]-a[1],xx=B[0]-A[0],yy=B[1]-A[1];
    const l=x*x+y*y,den=Math.sqrt(l*(xx*xx+yy*yy));
    if(den<1e-6)continue;
    const size=name.endsWith(" end")?radius*.82:radius;
    transforms.push({x,y,xx,yy,l,den,a,A,r2:size*size,priority});
  }
  const cloth=actor.pins.cloth,spine=bones.find(b=>b.name==="spine");
  let driftX=0,driftY=0,cx=0,cy=0,spread=1;
  if(cloth&&fabric&&spine&&part!=="arm"){
    cx=w*cloth[0]/100;cy=h*cloth[1]/100;
    const neck=actor.pins.neck,root=actor.pins.root;
    const length=Math.hypot((neck[0]-root[0])*w,(neck[1]-root[1])*h)/100;
    spread=(length*.67)**2;
    const lag=Math.min(.14,seconds),old=jointPose(actor,w,h,seconds?time*(seconds-lag)/seconds:0,seconds-lag);
    const prev=old.body([cx,cy]),now=jointPose(actor,w,h,time,seconds).body([cx,cy]);
    const dx=prev[0]-now[0],dy=prev[1]-now[1];
    const gain=fabric*.01;
    driftX=gain*(Math.max(-length*.05,Math.min(length*.05,dx))+.026*length*Math.sin(seconds*3.4+cx/w*5));
    driftY=gain*(Math.max(-length*.04,Math.min(length*.04,dy))+.012*length*Math.sin(seconds*4.6));
  }
  for(let i=0;i<rest.length;i+=2){
    const x=rest[i],y=rest[i+1];
    let sx=0,sy=0,total=0;
    for(const bone of transforms){
      const rx=x-bone.a[0],ry=y-bone.a[1];
      const q=(rx*bone.x+ry*bone.y)/bone.l,along=Math.min(1,Math.max(0,q));
      const d=((rx-bone.x*along)**2+(ry-bone.y*along)**2)/bone.r2;
      const r=1/(.13+blend*.005+d),weight=bone.priority*r*r*r;
      const side=(ry*bone.x-rx*bone.y)/bone.den;
      sx+=(bone.A[0]+bone.xx*q-bone.yy*side)*weight;
      sy+=(bone.A[1]+bone.yy*q+bone.xx*side)*weight;
      total+=weight;
    }
    const fall=driftX||driftY?Math.max(0,1-((x-cx)**2+(y-cy)**2)/spread)**2:0;
    pos[i]=(total?sx/total:x)+fall*driftX;
    pos[i+1]=(total?sy/total:y)+fall*driftY;
  }
  // Project edge lengths back toward rest, including both diagonals to resist shear.
  for(let pass=0;shape&&pass<4;pass++){
    for(let j=0;j<edges.length;j+=3){
      const k=pass%2?edges.length-j-3:j,a=edges[k],b=edges[k+1];
      const x=pos[b]-pos[a],y=pos[b+1]-pos[a+1],len=Math.sqrt(x*x+y*y);
      if(len<1e-5)continue;
      const gain=.0036*shape*(1-edges[k+2]/len);
      pos[a]+=gain*x;pos[a+1]+=gain*y;pos[b]-=gain*x;pos[b+1]-=gain*y;
    }
  }
  // A cropped torso must continue past the image boundary as it tilts.
  for(let i=0;i<pos.length;i+=2){
    const x=rest[i],y=rest[i+1];
    pos[i]=x+(pos[i]-x)*Math.min(1,Math.max(0,(Math.min(x,w-x)-mesh.step)/(w*.055)));
    pos[i+1]=y+(pos[i+1]-y)*Math.min(1,Math.max(0,(Math.min(y,h-y)-mesh.step)/(h*.09)));
  }
  return mesh;
}

// Map pixel centers back through each deformed triangle. Shared edges sample the
// same source coordinate. No antialiased Canvas clip boundaries between triangles.
export function paintSurface(mesh,src,dst,sample){
  const {rest,pos,faces,w,h}=mesh;
  dst.fill(0);
  for(let j=0;j<faces.length;j+=3){
    const a=faces[j],b=faces[j+1],c=faces[j+2];
    const x=pos[a],y=pos[a+1],bx=pos[b],by=pos[b+1],cx=pos[c],cy=pos[c+1];
    const det=(bx-x)*(cy-y)-(by-y)*(cx-x);
    if(det<=1e-6)continue;
    const l=Math.max(0,Math.floor(Math.min(x,bx,cx))),r=Math.min(w,Math.ceil(Math.max(x,bx,cx)));
    const lo=Math.max(0,Math.floor(Math.min(y,by,cy))),hi=Math.min(h,Math.ceil(Math.max(y,by,cy)));
    const ux=(cy-y)/det,uy=(x-cx)/det,vx=(y-by)/det,vy=(bx-x)/det;
    for(let row=lo;row<hi;row++)for(let col=l;col<r;col++){
      const dx=col+.5-x,dy=row+.5-y;
      const u=ux*dx+uy*dy,v=vx*dx+vy*dy;
      if(u<-.000001||v<-.000001||u+v>1.000001)continue;
      const px=rest[a]+u*(rest[b]-rest[a])+v*(rest[c]-rest[a])-.5;
      const py=rest[a+1]+u*(rest[b+1]-rest[a+1])+v*(rest[c+1]-rest[a+1])-.5;
      if(px<-.5||px>w-.5||py<-.5||py>h-.5)continue;
      const sx=Math.max(0,Math.min(w-1.000001,px)),sy=Math.max(0,Math.min(h-1.000001,py));
      const i=Math.floor(sx),k=Math.floor(sy),at=4*(i+k*w);
      sample(src,dst,4*(col+row*w),at,at+4*w,sx-i,sy-k);
    }
  }
}

export function meshSkin(plate,image,bones,layer){
  const w=plate.width,h=plate.height,actor=layer.solo;
  const cache=images.characterCache.get(image),g=plate.getContext("2d");
  const mesh=cache.mesh??=makeSurface(w,h,cache.base.data,actor.mesh.detail);
  poseSurface(mesh,bones,actor,layer.part,u,t);
  paintSurface(mesh,g.getImageData(0,0,w,h).data,cache.frame.data,blendCut);
  g.putImageData(cache.frame,0,0);
  return plate;
}
