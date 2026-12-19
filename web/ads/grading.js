import {h,btn} from "./ui.js";
import {renderFX} from "./fx_render.mjs";
import {N, defaults, looks, bake, sample, decode, encode, readCube, writeCube} from "./grade_logic.js";

const clamp = x=>Math.max(0,Math.min(255,x));
export function grading(p, lines, toast) {
  const library=p.cut?.grades;
  const stored=sid=>library?.looks[library.refs[sid]];
  const cache=new Map();
  const canvas=h("canvas",{cls:"ads-cut-video grade-image","aria-hidden":"true"});
  let draft=null, compare="after", histogram, previous, revision=0;
  let override=null;
  const state={canvas, stored, get dirty(){return !!draft || !!override?.dirty;},
    previewFX(sid,fx,dirty){override={sid,fx,dirty};revision++;},
    clear(){
    override=null;
    draft=null; histogram=null; compare="after"; revision++;
  }};

  state.paint=(v,sid,frame,clip)=>{
    const fx=clip.still ? null : override?.sid===sid ? override.fx : clip.vfx;
    const saved=stored(sid);
    const active=draft && (draft.scope==="film" || draft.sid===sid ||
      (draft.scope==="scene" && p.shots[draft.sid].scene===p.shots[sid]?.scene));
    const show=sid && (active || saved || histogram || fx);
    if (!show || v.seeking || v.readyState<2 || !v.videoWidth) {
      canvas.classList.remove("on"); previous=null;
      return;
    }
    if (!canvas.parentNode) v.parentNode.append(canvas);
    const key=[sid,frame,revision,v.currentTime].join("/");
    if (previous===key) return;
    previous=key;
    if (!active && saved && !cache.has(saved)) cache.set(saved,decode(saved.lut));
    const lut=active ? draft.lut : cache.get(saved);
    const ratio=Math.min(1,600/Math.max(v.videoWidth,v.videoHeight));
    const width=Math.round(v.videoWidth*ratio), height=Math.round(v.videoHeight*ratio);
    if (canvas.width!==width || canvas.height!==height) {canvas.width=width; canvas.height=height;}
    const g=canvas.getContext("2d",{willReadFrequently:true});
    g.drawImage(v,0,0,width,height);
    const image=g.getImageData(0,0,width,height), data=image.data;
    const match=lines[sid], bins=new Uint32Array(128), scale=(N-1)/255;
    for(let i=0;i<data.length;i+=4) {
      const col=(i/4)%width;
      if (compare==="after" || (compare==="split" && col>=width/2)) {
        if (match) for(let j=0;j<3;j++) data[i+j]=clamp(data[i+j]*match.a[j]+match.b[j]);
        if (lut) sample(lut,N,data[i]*scale,data[i+1]*scale,data[i+2]*scale,data,i);
      }
      if (histogram) bins[(data[i]*.2126+data[i+1]*.7152+data[i+2]*.0722)>>1]++;
    }
    if(fx && compare!=="before"){
      const before=compare==="split"?data.slice():null;
      renderFX(data,width,height,fx,frame-clip.start_f,clip.frames);
      if(before) for(let y=0;y<height;y++){
        const start=y*width*4;
        data.set(before.subarray(start,start+Math.floor(width/2)*4),start);
      }
    }
    g.putImageData(image,0,0);
    if(compare==="split") {g.fillStyle="#fff";g.fillRect(width/2,0,1,height);}
    if (histogram) {
      const ctx=histogram.getContext("2d"), peak=Math.max(1,...bins);
      ctx.clearRect(0,0,256,48);
      ctx.fillStyle="#f1c47d";
      bins.forEach((v,i)=>ctx.fillRect(2*i,48,2,-46*Math.sqrt(v/peak)));
    }
    for (const prop of ["transform","transformOrigin","clipPath"]) canvas.style[prop]=v.style[prop];
    canvas.style.filter=v.style.filter.replace(/url\([^)]+\)/g,"").trim();
    canvas.classList.add("on");
  };

  state.panel=(k,player,edit,colourSec)=>{
    const id=k.shot, original=stored(id);
    let s={...defaults,...original}, scope="clip", lut=original?decode(original.lut):bake(s);
    const panel=h("div",{cls:"grade-studio"});
    const note=h("span",{cls:"t-meta"});
    const controls=h("div",{cls:"grade-controls"});
    const buttons=h("div",{cls:"grade-looks"});
    histogram=h("canvas",{width:256,height:48,"aria-label":"Luminance histogram"});
    const repaint=()=>{
      revision++;
      if(player.index!==player.clips.indexOf(k)) { player.pause(); player.seek(k.start_f); }
      else player.repaint();
    };
    const update=()=>{
      lut=bake(s);
      draft={sid:id,scope,lut};
      note.textContent="Preview only · Apply to save";
      repaint();
    };
    const render=()=>{
      buttons.replaceChildren();
      const names={...looks};
      if(s.source) names.custom=s.title;
      for(const [key,name] of Object.entries(names)) {
        buttons.append(h("button",{type:"button",cls:"grade-look "+key,"aria-pressed":String(key===s.look),
          onclick:()=>{s.look=key;render();update();}},h("i"),h("span",{cls:"ellipsis"},name)));
      }
      controls.replaceChildren();
      for(const [key,label] of [["mix","Look mix"],["ev","Exposure"],["contrast","Contrast"],["sat","Saturation"],["warmth","Warmth"],["tint","Tint"],["shadows","Shadows"],["lights","Highlights"]]) {
        const value=()=>key==="ev"?(s.ev/10).toFixed(1)+" EV":s[key]+(key==="mix"?"%":"");
        const output=h("output",{cls:"t-mono"},value());
        const input=h("input",{type:"range","aria-label":label,min:key==="mix"?0:key==="ev"?-20:-100,max:key==="ev"?20:100,value:s[key],
          oninput:e=>{s[key]=Number(e.target.value);output.textContent=value();update();},
          ondblclick:()=>{s[key]=defaults[key]; input.value=s[key];output.textContent=value();update();}});
        controls.append(h("label",{cls:"t-meta"},label,input,output));
      }
    };
    const file=h("input",{type:"file",accept:".cube",hidden:true,onchange:async()=>{
      try {
        const f=file.files[0]; if(!f) return;
        if(f.size>20*1024*1024) throw Error("Choose a .cube smaller than 20 MB.");
        const source=encode(readCube(await f.text()));
        if(!panel.isConnected) return;
        s={...defaults,source,title:f.name.slice(0,80),look:"custom"};
        render();update();
      } catch(e) {toast(e.message,"bad");} finally {file.value="";}
    }});
    const save=()=>{
      const clean=s.look==="clean" && Object.keys(defaults).every(key=>key==="mix" || s[key]===defaults[key]);
      edit({id,scope,grade:clean?null:{...s,lut:encode(lut)}});
    };
    const download=()=>{
      const href=URL.createObjectURL(new Blob([writeCube(lut)],{type:"text/plain"}));
      h("a",{href,download:id+"-"+s.look+".cube"}).click();
      setTimeout(()=>URL.revokeObjectURL(href),3000);
    };
    const modes=h("div",{cls:"grade-modes"});
    for(const mode of ["before","split","after"]) modes.append(h("button",{type:"button","aria-pressed":String(compare===mode),
      onclick:e=>{
        compare=mode;
        for(const b of modes.children) b.setAttribute("aria-pressed",String(b===e.currentTarget));
        repaint();
      }},mode));
    const target=h("select",{"aria-label":"Apply grade to",onchange:e=>{scope=e.target.value;update();}},
      h("option",{value:"clip"},"This clip"),h("option",{value:"scene"},"Scene "+k.scene),h("option",{value:"film"},"All kept clips"));
    const reset=()=>{s={...defaults};render();update();};
    const revert=()=>{draft=null;s={...defaults,...original};lut=original?decode(original.lut):bake(s);render();note.textContent="Saved view";repaint();};
    note.textContent=original?"Saved grade":"Original clip";
    panel.append(h("div",{cls:"grade-bar"},target,btn("Apply grade",{main:true,onclick:save})),
      h("div",{cls:"grade-bar"},note,btn("Revert",{quiet:true,onclick:revert}),btn("Reset",{quiet:true,onclick:reset})),
      modes,buttons,controls,
      h("div",{cls:"grade-bar"},file,btn("Import .cube",{quiet:true,onclick:()=>file.click()}),btn("Save .cube",{quiet:true,onclick:download})),
      h("p",{cls:"t-meta"},"3D RGB · 17³ grid · LUT excludes scene matching"),
      h("div",{cls:"grade-scope"},histogram,h("span",{cls:"t-meta"},"Luma")),
      colourSec);
    render();
    return panel;
  };
  return state;
}
