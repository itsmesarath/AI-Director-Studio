import { h, btn } from "./ui.js";

const fps = 24;
export function thumbnail(src, k) {
  const width = 216, height = Math.round(width*k.height/k.width) || 120;
  const image = h("canvas", {width, height, "aria-hidden":"true"});
  queueMicrotask(()=>{
    if (!image.isConnected || !image.getContext) return;
    const v = document.createElement("video");
    v.muted = true;
    v.onloadedmetadata = ()=>{ v.currentTime = k.in_f/fps+0.01; };
    v.onseeked = ()=>{
      if (image.isConnected) image.getContext("2d").drawImage(v,0,0,width,height);
      v.removeAttribute("src");
      v.load();
    };
    v.src = src;
  });
  return image;
}
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
export function timecode(frame) {
  const f = Math.floor(frame);
  return [Math.floor(f/86400), Math.floor(f/1440)%60, Math.floor(f/24)%60, f%24]
    .map(n => String(n).padStart(2, "0")).join(":");
}

export function previewCamera(video, clips, i, frame, base) {
  const c = clips[i], fx = c.camera_fx;
  const f = clamp(Math.floor(frame - c.start_f), 0, c.frames-1);
  const t = f / Math.max(1, c.frames-1), ease = t*t*(3-2*t);
  if (fx && fx.move !== "locked") {
    const z = 1 + fx.amount/100 * ({ push: ease, pull: 1-ease }[fx.move] ?? 1);
    const x = { left: 1-ease, right: ease }[fx.move] ?? fx.x/100;
    const y = { up: 1-ease, down: ease }[fx.move] ?? fx.y/100;
    const d = 100*(1-1/z);
    video.style.transformOrigin = x*100+"% "+y*100+"%";
    video.style.transform = "scale("+z+")";
    video.style.clipPath = "inset("+[y,1-x,1-y,x].map(v=>v*d+"%").join(" ")+")";
  } else {
    video.style.transform = video.style.clipPath = "";
  }
  let filter = base;
  for (const j of [i,i+1]) {
    const a = clips[j-1], b = clips[j], transition = b?.camera_fx;
    if (!a || a.still || b?.still || !transition || transition.dip === "cut") continue;
    const n = Math.min(transition.span, Math.floor(a.frames/2), Math.floor(b.frames/2));
    const distance = j === i ? f : c.frames-1-f;
    if (n < 2 || distance >= n) continue;
    const v = distance/(n-1);
    filter += transition.dip === "black" ? " brightness("+v+")" : " invert(1) brightness("+v+") invert(1)";

  }
  video.style.filter = filter.trim();
}

function choices(label, options, current, onChange) {
  return h("label", { cls:"tl-choice t-meta" }, label,
    h("select", { "aria-label":label, onchange:e=>onChange(e.target.value) },
      Object.entries(options).map(([value,text]) => h("option", { value, selected:current===value }, text))));
}

export function profileMenu(set) {
  return choices("H.264 quality", { review:"Quick review · CRF 23", delivery:"Delivery · CRF 16", master:"High quality · CRF 12" }, "delivery", set);
}

export function cameraPanel(k, edit, player) {
  const fx = {move:"locked",amount:12,x:50,y:50,dip:"cut",span:8,...k.camera_fx};
  const save = () => edit({ id:k.shot, camera:fx });
  const slider = (key, label, min, max) => {
    const value = h("output", {cls:"t-mono"}, String(fx[key]));
    return h("label", {cls:"t-meta"}, label,
      h("input", {type:"range", min, max, value:fx[key], "aria-label":label,
        oninput:e=>{
          value.textContent = e.target.value;
          fx[key] = Number(e.target.value);
          k.camera_fx = {...fx};
          player.pause();
          player.seek(k.start_f + (key==="span" ? 1 : Math.floor(k.frames/2)));
        }, onchange:save}), value);
  };
  return h("div", {cls:"tl-camera"},
    choices("Movement", {locked:"Locked off",push:"Push in",pull:"Pull back",left:"Pan left",right:"Pan right",up:"Tilt up",down:"Tilt down"}, fx.move, v=>{fx.move=v; save();}),
    fx.move!=="locked" ? [slider("amount","Zoom %",1,40),
      !["left","right"].includes(fx.move) && slider("x","Focus X",0,100),
      !["up","down"].includes(fx.move) && slider("y","Focus Y",0,100)] : null,
    choices("Entry", {cut:"Straight cut",black:"Dip to black",white:"Dip to white"}, fx.dip, v=>{fx.dip=v; save();}),
    fx.dip!=="cut" && slider("span","Frames / side",2,24),
    h("div", {cls:"tl-tools"}, btn("Preview move", {quiet:true,onclick:()=>{ player.seek(Math.max(0,k.start_f-(fx.dip==="cut"?0:fx.span))); player.play(); }}),
      btn("Reset", {quiet:true, onclick:()=>edit({id:k.shot,camera:{}})})));
}

function gesture(node, start) {
  let swallow = false;
  node.addEventListener("click", e=>{ if (swallow) {e.stopImmediatePropagation(); e.preventDefault();} }, true);
  node.onpointerdown = e=>{
    if (e.button || !e.isPrimary) return;
    swallow = false;
    const update = start(e);
    if (!update) return;
    node.setPointerCapture(e.pointerId);
    let finish;
    node.onpointermove = ev=>{
      if (!swallow && Math.abs(ev.clientX-e.clientX)<3) return;
      swallow = true;
      finish = update(ev,ev.clientX-e.clientX);
    };
    node.onlostpointercapture = ev=>{
      node.onpointermove = node.onlostpointercapture = null;
      if (finish) finish(ev);
      setTimeout(()=>{swallow=false;},0);
    };
    node.onpointercancel = ()=>{ if(finish) finish(null); finish=null; };
  };
}

function draw(node, peaks, fraction=1) {
  if (!node || !peaks?.length) return;
  const data = peaks.slice(0, Math.ceil(peaks.length*fraction));
  const canvas = h("canvas", {width:data.length,height:64,"aria-hidden":"true"});
  const ctx = canvas.getContext("2d");
  const max = Math.max(6,...data);
  ctx.fillStyle = "#fff";
  data.forEach((v,i)=>{ const y = Math.max(1,Math.sqrt(v/max)*30); ctx.fillRect(i,32-y,1,2*y); });
  node.append(canvas);
}

export function editor({rows,scroll,ruler,blocks,soundRow,laneRows,el,c,ui,player,edit,ctx,edits}) {
  const {frames,clips} = el;
  const pct = f=>100*f/frames+"%";
  const delta = dx=>Math.round(dx*frames/rows.clientWidth);
  const at = e=>clamp(delta(e.clientX-rows.getBoundingClientRect().left),0,frames-1);
  const status = h("span",{cls:"t-meta tl-status"});
  const hint = "Drag clips to reorder · edges to trim · Alt bypasses snap";
  status.textContent = hint;
  const zoom = scale=>{
    ui.scale = scale;
    rows.style.minWidth = Math.round(el.seconds*scale)+"px";
    scroll.scrollLeft = rows.clientWidth*ui.at/frames-scroll.clientWidth/2;
    if (!player.playing) player.seek(ui.at);
  };
  const snap = h("input",{type:"checkbox",checked:ui.snap!==false,onchange:e=>{ui.snap=e.target.checked;}});
  const tools = h("div",{cls:"tl-tools"},status,
    ...["undo","redo"].map(key=>btn(key==="undo"?"Undo":"Redo", {quiet:true,disabled:!edits[key].length,onclick:()=>edit(edits[key].at(-1),key)})),
    h("label",{cls:"t-meta"},snap," Snap"),
    btn("−",{quiet:true,title:"Zoom out",onclick:()=>zoom(Math.max(0,rows.clientWidth/el.seconds/2))}),
    btn("Fit",{quiet:true,onclick:()=>zoom(0)}),
    btn("+",{quiet:true,title:"Zoom in",onclick:()=>zoom(Math.min(600,rows.clientWidth/el.seconds*2))}));
  ruler.onpointerdown = e=>{
    player.pause(); ruler.setPointerCapture(e.pointerId); player.seek(at(e));
    ruler.onpointermove = ev=>player.seek(at(ev));
    ruler.onlostpointercapture = ()=>{ruler.onpointermove=null;};
  };
  function bind(node, calc) {
    gesture(node, e=>{
      const original = node.style.cssText;
      const change = calc(e);
      return (ev,dx)=>{
        player.pause();
        const [label,body] = change(ev,delta(dx));
        node.classList.add("tl-drag");
        status.textContent = label;
        return up=>{
          node.style.cssText = original;
          node.classList.remove("tl-drag");
          status.textContent = hint;
          if (up && body) edit(body);
        };
      };
    });
  }
  clips.forEach(k=>{
    if (k.still) return;
    const node = blocks[k.shot];
    node.draggable = false;
    node.ondragstart = ()=>false;
    for (const edge of ["in","out"]) node.append(h("i",{cls:"tl-edge "+edge,"data-edge":edge,title:"Trim "+edge}));
    bind(node,e=>(ev,d)=>{
      const id = k.shot, edge = e.target.dataset.edge;
      if (edge) {
        const a = edge==="in" ? clamp(k.in_f+d,k.carry,k.out_f-12) : k.in_f;
        const b = edge==="out" ? clamp(k.out_f+d,a+12,k.total||k.out_f) : k.out_f;
        node.style.left = pct(k.start_f+a-k.in_f);
        node.style.width = pct(b-a);
        return [id+" · "+a+" – "+b+" · "+(b-a)+" frames",a!==k.in_f||b!==k.out_f ? {id,in:a,out:b}:null];
      }
      const target = clips.find(x=>at(ev)<x.start_f+x.frames);
      node.style.left = pct(clamp(k.start_f+d,0,frames-k.frames));
      const valid = target && !target.still && target.scene===k.scene && target.shot!==id;
      return [valid ? id+" → "+target.shot : "Drop on another clip in this scene",valid ? {id,target:target.shot}:null];
    });
  });
  const sound = i=>laneRows[i][1].firstElementChild;
  c.lanes.forEach((lane,i)=>{
    const node = sound(i);
    if (!node) return;
    bind(node,()=>(ev,d)=>{
      let f = Math.round(lane.start_s*fps)+d;
      if (ui.snap!==false && !ev.altKey) {
        const near = clips.map(k=>k.start_f).filter(v=>Math.abs(v-f)<=delta(7)).sort((a,b)=>Math.abs(a-f)-Math.abs(b-f));
        f = near[0] ?? f;
      }
      f = clamp(f,0,frames-1);
      node.style.left = pct(f);
      node.style.width = pct(Math.min(frames-f,(lane.seconds||el.seconds)*fps));
      return [lane.label+" · "+timecode(f),{lane:lane.n,frame:f}];
    });
  });
  if (typeof document !== "undefined" && ctx.get) queueMicrotask(async()=>{
    if (!rows.isConnected) return;
    try {
      const result = await ctx.get("/ads/api/cut/waves?name="+encodeURIComponent(ui.name));
      if (!rows.isConnected || c.rev!==result.rev) return;
      clips.forEach((k,i)=>draw(soundRow.children[i],result.waves[k.shot]));
      c.lanes.forEach((l,i)=>draw(sound(i),result.waves["lane"+l.n],l.seconds ? (el.seconds-l.start_s)/l.seconds : 1));
    } catch { status.textContent="Waveforms unavailable · editing remains enabled"; }
  });
  return tools;
}
