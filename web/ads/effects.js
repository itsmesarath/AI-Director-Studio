import {h,btn} from "./ui.js";
import {defaults} from "./fx_render.mjs";

const presets={
  "Sea mist":{weather:"fog",density:46,wind:8,glow:18,grain:6,start:15,middle:80,end:100},
  "Rain":{weather:"rain",density:62,wind:-35,glow:20},
  "Snow":{weather:"snow",density:48,wind:18,light:10,glow:20},
  "Dust":{weather:"dust",density:60,wind:-10,light:18,grain:7},
  "Sunset":{light:36,flare:46,leak:18,glow:42,grain:10,x:24,y:38,end:55},
  "Soft focus":{focus:75,x:50,y:42,grain:11,glow:30}
};
export function effectsPanel({k,player,edit,grade,ctx,stamp}){
  let s={...defaults,...k.vfx},dirty=false,bypass=false,version=0;
  const panel=h("div",{cls:"grade-studio fx-studio"});
  const note=h("p",{cls:"t-meta"},k.vfx?"Saved effects · "+k.shot:"Original · "+k.shot);
  const fields=h("div",{cls:"grade-controls"});
  const show=()=>{
    grade.previewFX(k.shot,bypass?null:s,dirty);
    if(player.clips[player.index]!==k){player.pause();player.seek(k.start_f);}
    else player.repaint();
  };
  const change=(reason="Preview only · Apply to save")=>{
    version++; dirty=true; bypass=false; compare.setAttribute("aria-pressed","false");
    note.textContent=reason; show();
  };
  const compare=btn("Bypass",{quiet:true,onclick:()=>{
    bypass=!bypass;compare.setAttribute("aria-pressed",String(bypass));show();
  }});
  const apply=btn("Apply effects",{main:true,onclick:()=>{
    const active=["light","flare","leak","focus","blur","grain","glow"].some(key=>s[key]>0) ||
      (s.weather!=="clear" && s.density>0);
    edit({id:k.shot,vfx:active?{...s}:null});
  }});
  const suggest=btn("AI suggest",{quiet:true,onclick:async()=>{
    const token=++version;
    suggest.disabled=true; note.textContent="Reading the shot with local AI…";
    try{
      const answer=await ctx.post("/ads/api/cut/effects_suggest",{...stamp,id:k.shot});
      if(!panel.isConnected || version!==token)return;
      s=answer.settings;render();change("AI preview · "+answer.reason);
    }catch(e){if(version===token)note.textContent=e.message;}
    finally{suggest.disabled=false;}
  }});
  function slider(key,label,at){
    const value=h("output",{cls:"t-mono"},String(s[key]));
    const input=h("input",{type:"range","aria-label":label,min:key==="wind"?-100:0,max:100,value:s[key],
      oninput:e=>{
        s[key]=Number(e.target.value);value.textContent=String(s[key]);
        if(at!=null){ player.pause();player.seek(k.start_f+Math.round(at*(k.frames-1))); }
        change();
      }});
    return h("label",{cls:"t-meta"},label,input,value);
  }
  function render(){
    const weather=h("select",{"aria-label":"Atmosphere",onchange:e=>{
      s.weather=e.target.value;if(!s.density && s.weather!=="clear")s.density=40;
      render();change();
    }},["clear","rain","snow","fog","dust"].map(v=>h("option",{value:v,selected:v===s.weather},v[0].toUpperCase()+v.slice(1))));
    fields.replaceChildren(h("label",{cls:"tl-choice t-meta"},"Atmosphere",weather));
    if(s.weather!=="clear") fields.append(slider("density","Density"));
    if(!["clear","fog"].includes(s.weather)) fields.append(slider("wind","Wind"));
    fields.append(h("p",{cls:"t-meta"},"Light & lens"),slider("light","Key light"),slider("flare","Lens flare"),
      slider("leak","Light leak"),slider("glow","Halation"),slider("grain","Film grain"),
      slider("focus","Iris blur"),slider("blur","Motion blur"),
      h("p",{cls:"t-meta"},"Light source & focus center"),slider("x","Horizontal"),slider("y","Vertical"),
      h("p",{cls:"t-meta"},"Strength keyframes · %"),slider("start","Start",0),slider("middle","Middle",.5),slider("end","End",1));
  }
  panel.append(h("div",{cls:"grade-bar"},apply,compare,suggest),note,
    h("div",{cls:"grade-looks"},Object.entries(presets).map(([name,value])=>h("button",{cls:"grade-look",type:"button",
      onclick:()=>{s={...defaults,...value};render();change();}},name))),
    h("div",{cls:"grade-bar"},
      btn("Play shot",{quiet:true,onclick:()=>{player.seek(k.start_f);player.play();}}),
      btn("Revert",{quiet:true,onclick:()=>{
        version++;s={...defaults,...k.vfx};dirty=false;bypass=false;compare.setAttribute("aria-pressed","false");
        note.textContent="Saved view · "+k.shot;render();grade.previewFX(k.shot,k.vfx||null,false);player.repaint();
      }}),
      btn("Reset",{quiet:true,onclick:()=>{s={...defaults};render();change();}})),fields);
  render();return panel;
}
