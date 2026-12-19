import {bodyPose} from "./animcode_skeleton.js";

export const joints={chest:["Chest",12,"root","neck"]};
for(const side of ["","b"]){
  const suffix=side?" B":" A";
  const arm=["shoulder"+side,"elbow"+side,"wrist"+side];
  const leg=["hip"+side,"knee"+side,"ankle"+side];
  for(const [key,label,max] of [["upperarm","Upper arm",24],["forearm","Forearm",32],["hand","Hand",28],
    ["thigh","Thigh",20],["shin","Shin",32],["foot","Foot",20]]){
    joints[key+side]=[label+suffix,max,...(["thigh","shin","foot"].includes(key)?leg:arm)];
  }
}

export function jointDegrees(keys,percent){
  if(!keys?.length)return 0;
  const i=keys.findIndex(([at])=>at>=percent);
  if(i<=0)return keys[i===0?0:keys.length-1][1];
  const [s,a]=keys[i-1],[e,b]=keys[i],v=(percent-s)/(e-s);
  return a+(b-a)*v*v*(3-2*v);
}

// Compose parent-relative angles over the solved reach and walk. Only the new
// pose is mutated. Every evaluation starts with the same calibrated rest rig.
export function jointPose(actor,w,h,u,seconds){
  const pose=bodyPose(actor,w,h,u,seconds);
  const angle=key=>jointDegrees(actor.tracks[key],100*u)*Math.PI/180;
  const hinge=([x,y],[X,Y],r)=>{
    const c=Math.cos(r),s=Math.sin(r);
    return ([a,b])=>[X+c*(a-x)-s*(b-y),Y+s*(a-x)+c*(b-y)];
  };
  const pivot=(a,b)=>a.map((v,i)=>v+.36*(b[i]-v));
  const spine=pose.bones.find(b=>b.name==="spine");
  const chest=spine?angle("chest"):0;
  let upper=p=>p;
  if(spine&&actor.tracks.chest){
    const a=pivot(spine.a,spine.b),A=pivot(spine.A,spine.B);
    upper=hinge(A,A,chest);
    pose.bones.push({...spine,name:"pelvis",b:a,B:A,radius:spine.radius*.72});
    spine.a=a;spine.A=A;spine.B=upper(spine.B);
    for(const bone of pose.bones)if(["head","crown","collar"].includes(bone.name)){
      bone.A=upper(bone.A);bone.B=upper(bone.B);
    }
    const body=pose.body;
    pose.body=p=>upper(body(p));
  }
  for(const arm of [true,false])for(const side of ["","b"]){
    const name=(arm?"arm":"leg")+side;
    const [first,second]=pose.bones.filter(b=>b.name===name);
    const last=pose.bones.find(b=>b.name===name+" end");
    if(!first||!second||!last)continue;
    const swing=(arm?chest:0)+angle((arm?"upperarm":"thigh")+side);
    const bend=swing+angle((arm?"forearm":"shin")+side);
    const turn=bend+angle((arm?"hand":"foot")+side);
    const keys=arm?["upperarm","forearm","hand"]:["thigh","shin","foot"];
    if(!(arm&&actor.tracks.chest)&&!keys.some(k=>actor.tracks[k+side]))continue;
    const A=arm?upper(first.A):first.A;
    const B=hinge(first.A,A,swing)(first.B);
    const C=hinge(second.A,B,bend)(second.B);
    const rotate=hinge(last.A,C,turn);
    const pin=actor.pins[(arm?"tip":"toe")+side];
    if(pin&&(!arm||side)){
      const [x,y]=pin,tip=[x*w/100,y*h/100];
      if(Math.hypot(tip[0]-last.a[0],tip[1]-last.a[1])>1){
        last.b=tip;
        last.B=arm?pose.hands[name](tip):tip.map((v,i)=>v+last.A[i]-last.a[i]);
      }
    }
    first.A=A;first.B=second.A=B;second.B=C;
    last.B=rotate(last.B);last.A=C;
    // Keep distal influence local to the wrist or ankle. A folded hand should
    // not drag a nearby sleeve or shoulder along with it.
    last.radius=Math.min(last.radius,first.radius*1.14);
    if(arm){
      const hand=pose.hands[name];
      pose.hands[name]=p=>rotate(hand(p));
    }
  }
  return pose;
}
