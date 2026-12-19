import {spawn} from "node:child_process";
import {once} from "node:events";
import {readFileSync} from "node:fs";
import {renderFX} from "../web/ads/fx_render.mjs";

const {ff,src,out,filter,width,height,frames,settings}=JSON.parse(readFileSync(0,"utf8"));
const run=(args,stdio)=>{
  const child=spawn(ff,["-v","error","-xerror","-nostdin",...args],{stdio,windowsHide:true});
  child.done=once(child,"exit");
  return child;
};
const input=run(["-i",src,"-an","-vf",filter,"-frames:v",String(frames),"-pix_fmt","rgba","-f","rawvideo","pipe:1"],["ignore","pipe","inherit"]);
const output=run(["-f","rawvideo","-pix_fmt","rgba","-s",width+"x"+height,"-r","24","-i","pipe:0","-c:v","libx264","-preset","veryfast","-crf","10","-pix_fmt","yuv420p",out],["pipe","ignore","inherit"]);
const bytes=width*height*4;
let frame=new Uint8ClampedArray(bytes),pos=0,index=0;
try {
  for await (const chunk of input.stdout){
    for(let i=0;i<chunk.length;){
      const size=Math.min(bytes-pos,chunk.length-i);
      frame.set(chunk.subarray(i,i+size),pos); i+=size; pos+=size;
      if(pos===bytes){
        renderFX(frame,width,height,settings,index++,frames);
        if(!output.stdin.write(Buffer.from(frame.buffer))) await once(output.stdin,"drain");
        frame=new Uint8ClampedArray(bytes); pos=0;
      }
    }
  }
  output.stdin.end();
  if((await input.done)[0]!==0 || (await output.done)[0]!==0 || index!==frames || pos)
    throw Error("Incomplete effect pass: "+index+" of "+frames+" frames.");
} finally {
  input.kill(); output.kill();
}
