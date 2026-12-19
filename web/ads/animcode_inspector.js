import {h,btn} from "./ui.js";
const el=(cls,...kids)=>h("div",{cls},kids);
const button=(text,action,title=text)=>btn(text,{title,onclick:action});
const clamp=(x,a,b)=>Math.max(a,Math.min(x,b));
const kinds=["path","text","image","art","solid","butterfly","rain","dust","petals","light","coast","orbit","montage"];
export function layerPanel(host,layers,io){
  let index=0,point=0;
  const draw=()=>{
    host.replaceChildren();
    if(!layers){
      host.append(el("ac-intro","Describe a scene above to create editable layers. Custom scripts stay in the code editor.",
        button("Create layer scene",io.create)));
      return;
    }
    const choose=h("select",{"aria-label":"New layer type"},kinds.map(k=>h("option",{value:k},k)));
    const commit=()=>{io.change(layers);draw();};
    function add(){
      const kind=choose.value;
      if(layers.length>=16){io.warn("Use up to 16 layers.");return;}
      if(["art","image","montage"].includes(kind)&&!io.images()){io.warn("Choose or import an image first.");return;}
      const content=kind==="path"?"M50 0 L62 38 L100 50 L62 62 L50 100 L38 62 L0 50 L38 38 Z":kind==="text"?"After the rain":"0";
      layers.push({kind,name:kind+" "+(layers.length+1),color:"#ffbf66",content,amount:50,keys:[[0,50,50,100,0,100]],visible:true});
      index=layers.length-1;point=0;commit();
    }
    host.append(el("ac-row",h("strong",{},layers.length+" layers"),choose,button("+ Add",add)));
    const layer=layers[index];
    const list=el("ac-stack");
    layers.forEach((l,i)=>{
      const focus=button(l.name,()=>{index=i;point=0;draw();});
      focus.setAttribute("aria-pressed",String(index===i));
      list.append(el("ac-layer"+(index===i?" chosen":""),button(l.visible?"●":"○",()=>{l.visible=!l.visible;commit();},"Show / hide "+l.name),focus,h("small",{},l.kind)));
    });
    function update(k,v){layer[k]=v;io.change(layers);}
    function move(delta){
      const other=index+delta;
      if(!layers[other])return;
      [layers[index],layers[other]]=[layers[other],layer];index=other;commit();
    }
    const label=(title,field)=>h("label",{},h("small",{},title),field);
    const input=(title,value,onchange,type="text",opts={})=>h("input",{"aria-label":title,value,type,...opts,onchange:e=>onchange(e.target.value)});
    const name=input("Layer name",layer.name,v=>{layer.name=v.trim()||layer.kind;commit();},"text",{maxlength:45});
    host.append(list,el("ac-row ac-layer-tools",name,input("Layer color",layer.color,x=>update("color",x),"color"),
      button("↑",()=>move(-1),"Earlier in draw order"),button("↓",()=>move(1),"Later in draw order"),
      button("×",()=>{if(layers.length===1)return;for(const r of layers)if(layer.actors?.some(a=>a.name===r.link?.name))delete r.link;
        layers.splice(index,1);index=0;point=0;commit();},"Delete layer")));
    if(layer.kind==="art"){
      host.append(button(layer.actors?.length?"Edit characters · "+layer.actors.map(a=>a.name).join(", "):"Add characters",
        ()=>io.characters(layers.filter(x=>x.kind==="art").indexOf(layer))));
    }
    if(["text","path","art","image"].includes(layer.kind)){
      const title=layer.kind==="text"?"Text":layer.kind==="path"?"SVG path":"Image index";
      if(layer.kind==="art"||layer.kind==="image"){
        const pick=h("select",{"aria-label":"Image index"},Array.from({length:io.images()},(_,i)=>h("option",{value:i},"Image "+i)));
        pick.value=layer.content;pick.onchange=()=>{
          if(layer.actors?.length){pick.value=layer.content;io.warn("Remove the actors before replacing their artwork.");return;}
          update("content",pick.value);
        };host.append(label(title,pick));
      }else host.append(label(title,input(title,layer.content,v=>update("content",v),"text",{maxlength:850})));
    }else if(["rain","dust","butterfly","light","petals"].includes(layer.kind)){
      host.append(label("Intensity",input("Intensity",layer.amount,v=>update("amount",Number(v)),"range",{min:0,max:100})));
    }
    const keys=layer.keys,k=keys[point];
    function sort(next){keys.sort((a,b)=>a[0]-b[0]);point=keys.indexOf(next);commit();io.seek(next[0]);}
    function addPoint(){
      const time=Number(io.time().toFixed(2));
      if(keys.length>=10||keys.some(x=>x[0]===time)){io.warn("Use a new time and up to ten keys.");return;}
      const j=keys.findIndex(x=>x[0]>=time),a=j===-1?keys.at(-1):keys[Math.max(0,j-1)],b=keys[j]||a;
      const r=a===b?0:(time-a[0])/(b[0]-a[0]);
      const next=a.map((v,n)=>n?Number((v+(b[n]-v)*r*r*(3-2*r)).toFixed(2)):time);
      keys.push(next);sort(next);
    }
    const ticks=el("ac-keyframes",keys.map((row,i)=>{
      const b=button((row[0]*io.seconds()/100).toFixed(2)+"s",()=>{point=i;draw();io.seek(row[0]);});
      b.setAttribute("aria-pressed",String(i===point));return b;
    }));
    const grid=el("ac-keygrid");
    const fields=[["Time %",0,100],["X %",-100,200],["Y %",-100,200],["Scale %",0,600],["Angle °",-1080,1080],["Opacity %",0,100]];
    fields.forEach(([title,min,max],i)=>grid.append(label(title,input(title,k[i],v=>{
      const value=clamp(Number(v),min,max);
      if(!i&&keys.some(x=>x!==k&&x[0]===value)){io.warn("That keyframe already exists.");draw();return;}
      k[i]=value;sort(k);
    },"number",{min,max,step:"any"}))));
    host.append(el("ac-row",h("strong",{},"Keyframes"),button("+ At playhead",addPoint),
      button("−",()=>{if(keys.length>1){keys.splice(point,1);point=0;commit();}},"Remove keyframe")),ticks,grid);
  };
  draw();
}
