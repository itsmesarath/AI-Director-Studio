import { h, btn } from "./ui.js";
import { depthField, depthMesh } from "./set_depth.js";
import { surfaceAtlas, suggest, toggleSurface, materials, isCover } from "./set_surfaces.js";
import { freshLook, preset, presets, shotIds, camera, crop, paint } from "./filmset_render.js";

const approved = it => it?.versions?.find(v => v.n === it.approved && v.file);
const meta = text => h("p", { cls: "t-meta" }, text);
const clone = obj => JSON.parse(JSON.stringify(obj));
const isLook = v => v?.provenance?.recipe === "set_look";

export function setButton(ctx, it, shot, selected) {
  if (it?.kind !== "place") return null;
  const v = shot ? approved(it) : selected;
  if (!v || (!isLook(v) && v.n !== it.approved)) return null;
  return btn(shot ? "Set Studio · " + it.name : isLook(v) ? "Remix set look" : "Open Set Studio",
    { icon: "sun", onclick: () => openSet(ctx, it, v, shot) });
}

export function openSet(ctx, it, version, shot) {
  const { S, media, dialog, post, get, reload, toast } = ctx;
  const name = S.name, p = S.data.project, saved = isLook(version) ? version.provenance : null;
  const origin = saved ? p.library[saved.plate] : it, plate = approved(origin);
  if (!plate || (saved && (isLook(plate) || plate.sha256 !== version.inputs?.items?.[origin.id]))) {
    toast("The source changed. Open the approved original in the Library.", "bad"); return;
  }
  const ids = shotIds(p, it.id), frameKey = { name, id: it.id, sha: version.sha256, shot: shot?.id };
  let s = clone(saved?.settings || freshLook()), tab = shot ? "Camera" : "Light", lamp = "warm";
  let ready = false, busy = false, compare = false, playing = false, start = 0, tick = 0;
  let info, cam, frameError = "", anim, throughCamera = false;
  let field, measuring=false, depthError="", depthView="Look", mesh, points=null;
  let parked, cached=false;
  const sweep={truck:0};
  const onDepth=()=>tab==="Depth";
  const depthMissing=()=>s.depth && s.depth.digest!==field?.digest;
  let atlas, scanning=false, scanError="", showRegions=true;
  const surfacesMissing=()=>s.depth?.surfaces && s.depth.surfaces.digest!==atlas?.digest;
  const regionsVisible=()=>onDepth() && depthView==="Surfaces" && showRegions && !compare &&
    !points && atlas && s.depth?.surfaces && !surfacesMissing();
  const original = new Image(), used = saved && shot ? new Image() : original;
  const work = h("canvas"), screen = h("canvas", { "aria-label": "Location preview" });
  const title = h("span"), caption = meta("Loading the approved picture…"), panel = h("div", { cls:"fs-panel" });
  const switches = h("div", { cls:"fs-tabs" }), actions = h("div", { cls:"fs-toolbar" });
  const label = h("input", { placeholder:"Name this look", maxlength:40, "aria-label":"Look name" });
  const why = h("span",{ cls:"grow t-meta", role:"status" });
  const save = btn("Save draft look", { main:true, disabled:true, onclick:commit });
  const close = btn("Close", { quiet:true, onclick:() => d.remove() });
  const body = h("div", { cls:"fs-room" },
    h("div", { cls:"fs-stage" }, h("div",{cls:"fs-top"}, title, actions),
      h("div",{cls:"fs-view"}, screen), caption),
    h("div",{cls:"fs-controls"}, switches, panel));
  const d = dialog("Set Studio · " + it.name, body, [why, close, save], {stay:true});
  d.setAttribute("data-keep","");
  const inCamera = () => tab === "Camera";
  const rect = () => info ? crop(info.ratio,cam.zoom,cam.pan,cam.tilt) : [0,0,1,1];
  async function scan(generate) {
    if (!field || !s.depth || depthMissing() || scanning || busy) return;
    scanning=true;scanError="";playing=compare=false;
    if (generate) depthView="Surfaces";
    refresh();
    try {
      const r=await post("/ads/api/library/set_surfaces",{name,id:origin.id,sha:plate.sha256,generate});
      if (!r.png) {scanError="Scan the location again to restore the saved regions.";return;}
      const map=new Image();
      map.src="data:image/png;base64,"+r.png;
      await map.decode();
      if (!d.isConnected) return;
      atlas=surfaceAtlas(map,r,field.preview.width,field.preview.height);
      if (surfacesMissing()) scanError="The scan changed. Review new regions before saving.";
      else if (!r.items.length) scanError="No reliable surfaces found. Manual shelter is still available.";
      else if (!s.depth.surfaces) {
        s.depth.surfaces=suggest(r.items,r.digest);
        const lamp=r.items.find((it,i)=>it.kind==="lamp" && s.depth.surfaces.enabled.includes(i+1));
        if (lamp && !saved && s.warm.x===28 && s.warm.y===40) aimAt(lamp);
      }
    } catch (e) {scanError=e.bare?"Restart Studio to enable surface detection.":e.message;}
    finally {scanning=false;if (d.isConnected) refresh();}
  }
  async function measure(generate,withRegions=false) {
    if (measuring || busy) return;
    measuring=true; depthError=""; refresh();
    try {
      const r=await post("/ads/api/library/set_depth",{name,id:origin.id,sha:plate.sha256,generate});
      if (!r.png) {
        depthError=r.installed ? "Rebuild the depth map to remix this look." : "Install Depth Anything V2 Small in Model Center under Visual continuity.";
        return;
      }
      const map=new Image();
      map.src="data:image/png;base64,"+r.png;
      await map.decode();
      if (!d.isConnected) return;
      field=depthField(map,r.digest); cached=r.cached;
      if (s.depth && depthMissing()) {
        depthError="The saved map differs from this estimate. Review the new map before using it.";
      } else {
        s.depth ??= {digest:r.digest, amount:90, dry:[]};
      }
      if (generate) depthView="Map";
      if (!depthMissing() && (withRegions || s.depth.surfaces)) {
        measuring=false;
        await scan(withRegions);
      }
    } catch (e) { depthError=e.bare ? "Restart Studio to enable depth." : e.message; }
    finally { measuring=false; if (d.isConnected) refresh(); }
  }
  function overlay(c,w,hgt) {
    c.save();
    c.strokeStyle="#fff"; c.lineWidth=2; c.fillStyle="#3cd7cd44";
    for (const shape of [...s.depth.dry,points]) {
      c.beginPath();
      for (const [px,py] of shape) c.lineTo(px*w,py*hgt);
      if (shape.length>=3) { c.closePath(); c.fill(); }
      c.stroke();
      for (const [px,py] of shape) c.strokeRect(px*w-3,py*hgt-3,6,6);
    }
    c.restore();
  }
  function draw(t = 0) {
    if (!ready) return;
    const framed = (inCamera() || throughCamera) && !compare && info;
    screen.classList.toggle("fs-crop",!!framed);
    const frame = framed ? rect() : [0,0,1,1];
    const [x,y,w,hgt] = frame;
    const image = inCamera() ? used : original;
    const k = Math.min(1, 1152/Math.max(image.naturalWidth,image.naturalHeight));
    const W = Math.round(k*image.naturalWidth), H = Math.round(k*image.naturalHeight);
    let from = image;
    if (!compare && !inCamera()) {
      if (work.width !== W || work.height !== H) { work.width=W; work.height=H; }
      paint(work,image,s,t,field,atlas); from=work;
      if (onDepth() && field && !points) {
        if (depthView==="Map") from=field.preview;
        if (depthView==="Parallax" && mesh) {
          const slide=playing ? (sweep.truck || 65)*Math.sin(t*Math.PI/4) : sweep.truck;
          from=mesh(work,field,slide);
        }
      }
    }
    const sw = Math.max(1,Math.round(W*w)), sh = Math.max(1,Math.round(H*hgt));
    if (screen.width !== sw || screen.height !== sh) { screen.width=sw; screen.height=sh; }
    const c = screen.getContext("2d");
    c.clearRect(0,0,sw,sh);
    c.drawImage(from, x*from.width,y*from.height,w*from.width,hgt*from.height,0,0,sw,sh);
    if (regionsVisible()) c.drawImage(atlas.layers(s.depth.surfaces,s.wind).overlay,0,0,sw,sh);
    if (onDepth() && points) overlay(c,sw,sh);
    title.textContent = compare ? "SOURCE" : inCamera() ? shot.id + "  /  FRAMING" : "SET  /  LIVE";
    if (!compare && !inCamera() && s.depth && !depthMissing()) title.textContent="SET  /  DEPTH";
    caption.textContent = inCamera() ? "Current shot reference · " + (compare || !info ? "Full set" : "Background crop only") :
      onDepth() && !compare ? (points ? "Click around the dry area, then finish the outline." :
        regionsVisible() ? "Click a region to switch its effects on or off. Teal shows suggested shelter." :
        depthView==="Map" ? "White is nearer to the camera. Black is farther away." :
        depthView==="Parallax" ? "Camera study only · hidden edges may stretch." :
        "Location preview · use Light or Weather to change the look.") :
      framed ? "Framing preview · the draft keeps the full location." :
      tab === "Light" ? "Click the picture to position the " + lamp + " light." :
      "Rain moves in preview. The draft uses the first frame.";
  }
  function loop(now) {
    if (!playing || !d.isConnected) return;
    if (now-tick >= 40) { draw((now-start)/1000); tick=now; }
    anim=requestAnimationFrame(loop);
  }
  function slider(text,obj,key,min=0,max=100,step=1,unit="%") {
    const value = h("output");
    const show = () => value.textContent = Number(obj[key].toFixed(step < 1 ? 2 : 0)) + unit;
    const el = h("input",{type:"range", min,max,step,value:obj[key],"aria-label":text,
      oninput:() => { obj[key]=Number(el.value); show(); draw(); }});
    show();
    return h("label",{cls:"fs-range"}, h("span",{},text), value, el);
  }
  function choice(text,selected,click) {
    const el = btn(text,{quiet:true,onclick:click});
    el.setAttribute("aria-pressed",String(selected)); return el;
  }
  function tabs() {
    switches.replaceChildren(...(shot ? ["Camera","Light","Weather","Depth"] : ["Light","Weather","Depth"]).map(key =>
      choice(key,tab===key,() => { if (points) return; tab=key; compare=false; playing=false; throughCamera=false; refresh(); })));
    if (points) for (const el of switches.children) el.disabled=true;
  }
  function transport() {
    if (points) { actions.replaceChildren(); return; }
    actions.replaceChildren(choice(compare ? "Show preview" : "Compare",compare,() => {compare=!compare;transport();draw();}));
    if (info && !inCamera() && !onDepth()) actions.append(choice(shot.id + " crop",throughCamera,() => {
      throughCamera=!throughCamera; compare=false; transport(); draw();
    }));
    const moving=onDepth() && depthView==="Parallax" && mesh;
    if (onDepth() && depthView==="Surfaces" && s.depth?.surfaces && !surfacesMissing()) {
      actions.append(choice("Regions",showRegions,()=>{showRegions=!showRegions;compare=false;draw();transport();}));
    }
    if (tab==="Weather" || moving) actions.append(choice(moving ? (playing ? "Stop slide" : "Play slide") :
      (playing ? "Pause rain" : "Play rain"),playing,() => {
      if (!moving && !playing && !s.rain) { s.rain=38; refresh(); }
      playing=!playing; compare=false; transport();
      cancelAnimationFrame(anim);
      if (playing) { start=performance.now(); anim=requestAnimationFrame(loop); } else draw();
    }));
  }
  function aimAt(it) {
    Object.assign(s.warm,{x:Math.round(100*it.x),y:Math.round(100*it.y)});
  }
  function surfaceControls() {
    if (scanError) panel.append(h("p",{cls:"t-meta fs-warn"},scanError));
    const cfg=s.depth.surfaces;
    if (!cfg || surfacesMissing()) {
      panel.append(meta("Grounding DINO finds objects. SAM 2 outlines them locally. Choose which areas react to light and rain."));
      if (atlas?.items.length) panel.append(btn("Use new regions",{onclick:()=>{
        s.depth.surfaces=suggest(atlas.items,atlas.digest);scanError="";showRegions=true;refresh();
      }}));
      else if (!atlas) panel.append(btn("Find surfaces",{main:true,onclick:()=>scan(true)}));
      if (cfg) panel.append(btn("Continue without surfaces",{onclick:()=>{delete s.depth.surfaces;scanError="";refresh();}}));
      return;
    }
    const list=h("div",{cls:"fs-materials"});
    const counts={};
    atlas.items.forEach(({kind,score},i)=>{
      const id=i+1, on=cfg.enabled.includes(id);
      const [word,color]=materials[kind];
      counts[kind]=(counts[kind]||0)+1;
      const text=word+(atlas.items.filter(t=>t.kind===kind).length>1?" "+counts[kind]:"");
      const chip=choice(text,on,()=>{toggleSurface(cfg,id);refresh();});
      chip.style.setProperty("--region",color);
      chip.title=text+" · detector score "+score.toFixed(2);
      list.append(chip);
      if (on && isCover(kind)) {
        const protect=choice("Shelter under "+text.toLowerCase(),cfg.shelter.includes(id),()=>{
          cfg.shelter=cfg.shelter.includes(id)?cfg.shelter.filter(v=>v!==id):[...cfg.shelter,id];
          showRegions=true;compare=false;refresh();
        });
        protect.style.setProperty("--region","#39e4de");
        list.append(protect);
      }
    });
    panel.append(meta(cfg.enabled.length+" of "+atlas.items.length+" active · check the outlines before saving."),list);
    const lampIndex=atlas.items.findIndex((it,i)=>it.kind==="lamp" && cfg.enabled.includes(i+1));
    if (lampIndex>=0) panel.append(btn("Aim warm light at lamp",{icon:"sun",onclick:()=>{
      const it=atlas.items[lampIndex];
      aimAt(it);
      s.warm.power ||= 65;
      showRegions=compare=false;refresh();
    }}));
    panel.append(meta("Warm light brightens windows. Rain adds reflections on paving and ripples in puddles. To replace estimated shelter, turn it off and use Mark shelter in Look."),
      btn("Disable surfaces",{quiet:true,onclick:()=>{delete s.depth.surfaces;depthView="Look";refresh();}}));
  }
  function depthControls() {
    if (depthError) panel.append(h("p",{cls:"t-meta fs-warn"},depthError));
    if (measuring) { panel.append(meta("Reading the location locally…")); return; }
    if (scanning) { panel.append(meta("Finding surfaces and tracing their outlines locally…"));return; }
    if (!field) {
      panel.append(meta("Separate foreground and background for light, mist and rain. The map stays on this computer and is reused for this picture."),
        btn("Analyze scene",{icon:"focus",main:true,onclick:()=>measure(true,true)}),
        meta("Includes automatic surface detection for lighting, rain and shelter."),
        btn("Build depth map",{onclick:()=>measure(true)}));
      if (s.depth) panel.append(btn("Continue without depth",{onclick:()=>{delete s.depth;depthError="";refresh();}}));
      return;
    }
    if (points) {
      panel.append(meta(points.length+" of 64 points · rain will be hidden inside this area."),
        btn("Finish shelter",{main:true,disabled:points.length<3,onclick:()=>{s.depth.dry.push(points);points=null;refresh();}}),
        btn("Undo point",{disabled:!points.length,onclick:()=>{points.pop();refresh();}}),
        btn("Cancel outline",{quiet:true,onclick:()=>{points=null;refresh();}}));
      return;
    }
    const modes=s.depth && !depthMissing()?["Look","Map","Surfaces","Parallax"]:["Look","Map","Parallax"];
    if (depthView==="Surfaces" && !modes.includes(depthView)) depthView="Look";
    panel.append(h("div",{cls:"fs-tabs"},modes.map(mode=>choice(mode,depthView===mode,()=>{
      if (mode==="Parallax" && !(mesh ??= depthMesh())) {toast("Parallax needs WebGL 2. Lighting and weather remain available.","bad");return;}
      depthView=mode;compare=playing=false;refresh();
    }))));
    if (depthView==="Surfaces") {surfaceControls();return;}
    if (surfacesMissing()) panel.append(meta("Open Surfaces to review the saved scan."));
    if (depthView==="Parallax") panel.append(slider("Camera slide",sweep,"truck",-100,100),
      meta("Preview a small sideways move through a mesh of the visible surfaces. The saved picture keeps its original viewpoint."));
    else panel.append(meta((cached ? "Cached" : "Measured locally")+" · "+field.preview.width+" × "+field.preview.height+" · relative distance"));
    if (depthMissing() || !s.depth) {
      panel.append(btn("Use this map",{onclick:()=>{
        s.depth={...(s.depth || parked || {amount:90,dry:[]}),digest:field.digest};depthError="";refresh();
      }}));return;
    }
    panel.append(slider("Depth strength",s.depth,"amount",1),
      meta("Light falls off across depth changes. Mist builds in the distance and nearer surfaces hide distant rain."),
      btn("Mark shelter",{disabled:s.depth.dry.length>=12,onclick:()=>{points=[];compare=playing=false;depthView="Look";refresh();}}),
      meta(s.depth.dry.length+" dry area"+(s.depth.dry.length===1?"":"s")+" · draw beneath a roof or umbrella to exclude added rain."),
      s.depth.dry.length ? btn("Remove last shelter",{quiet:true,onclick:()=>{s.depth.dry.pop();refresh();}}) : "",
      btn("Turn depth off",{quiet:true,onclick:()=>{parked=s.depth;delete s.depth;refresh();}}));
  }
  function refresh() {
    tabs(); transport(); screen.style.cursor=points || (tab==="Light" && !throughCamera) ? "crosshair" : "default";
    if (regionsVisible()) screen.style.cursor="pointer";
    save.disabled = busy || !ready || measuring || scanning || !!points || (inCamera() ? !info : !!depthMissing() || !!surfacesMissing());
    save.querySelector("span").textContent = inCamera() ? "Save " + shot.id + " framing" : "Save draft look";
    why.textContent = inCamera() ? "Saves only the crop in Blocking. Review character placement before remaking the still." :
      "Saves a full-size Library draft. Approve it, then use Which version on the Board.";
    panel.replaceChildren();
    if (inCamera()) {
      if (info) panel.append(
        slider("Zoom",cam,"zoom",1,10,.01,"×"), slider("Pan",cam,"pan"), slider("Tilt",cam,"tilt"),
        btn("Reset framing",{quiet:true,onclick:() => {cam=camera(info.ratio); refresh();}}),
        meta("Zoom in to pan or tilt within the picture. Light and weather edits stay separate from this shot."),
        meta(info.blocking ? "Current boxes stay in frame coordinates." : "Saving also keeps the proposed character and prop positions."));
      else {
        panel.append(meta(frameError || "Checking the shot framing…"));
        if (frameError) why.textContent="The shot and its references are unchanged.";
      }
    } else if (onDepth()) {
      depthControls();
      if (!points) panel.append(label);
      why.textContent="Only the full-size look is saved. Map and parallax are inspection views.";
    } else {
      if (depthMissing()) panel.append(meta(measuring ? "Loading saved depth…" : "Review the depth map in Depth before saving."));
      else if (surfacesMissing()) panel.append(meta(scanning ? "Loading surface map…" : "Review Surfaces in Depth before saving."));
      const row = h("div",{cls:"fs-presets"}, Object.keys(presets).map(key =>
        btn(key,{quiet:true,onclick:() => {s=preset(key,s); playing=false; compare=false; refresh();}})));
      panel.append(row);
      if (tab==="Light") panel.append(
        slider("Exposure",s,"exposure",-100),slider("Temperature",s,"warmth",-100),
        h("div",{cls:"fs-tabs"}, ["warm","cool"].map(key =>
          choice(key==="warm" ? "Warm light" : "Cool light",lamp===key,() => {lamp=key;refresh();}))),
        slider("Intensity",s[lamp],"power"), slider("Spread",s[lamp],"radius",5),
        h("div",{cls:"fs-pair"},slider("Across",s[lamp],"x"),slider("Down",s[lamp],"y")));
      else panel.append(slider("Rain",s,"rain"),slider("Wind",s,"wind",-100),slider("Mist",s,"mist"),
        meta(s.depth ? "Rain uses four distance layers. Mark shelter in Depth to keep areas dry." :
          "Use Depth to separate rain by distance or protect sheltered areas."));
      panel.append(label);
    }
    panel.append(h("div",{cls:"fs-links"}, meta(ids.length + (ids.length===1 ? " shot uses" : " shots use") + " this location"),
      h("div",{},ids.map(id => h("span",{title:p.shots[id].title},id)))));
    draw();
  }
  screen.addEventListener("click",e => {
    if (regionsVisible() && ready && !busy) {
      const b=screen.getBoundingClientRect();
      const id=atlas.pick((e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height);
      if (id) {toggleSurface(s.depth.surfaces,id);refresh();}
      return;
    }
    if (points && points.length<64 && ready && !busy) {
      const box=screen.getBoundingClientRect();
      const norm=x=>Math.min(1,Math.max(0,+x.toFixed(5)));
      points.push([norm((e.clientX-box.left)/box.width),norm((e.clientY-box.top)/box.height)]);
      refresh();return;
    }
    if (tab!=="Light" || !ready || busy || throughCamera) return;
    const box = screen.getBoundingClientRect();
    const pct = a => Math.min(100,Math.max(0,Math.round(a*100)));
    Object.assign(s[lamp],{x:pct((e.clientX-box.left)/box.width),y:pct((e.clientY-box.top)/box.height),power:s[lamp].power || 60});
    compare=false;refresh();
  });
  async function commit() {
    if (busy || !ready || S.name !== name) return;
    if (!inCamera() && !label.value.trim()) { label.focus(); why.textContent="Name this look before saving."; return; }
    busy=true; playing=false; save.disabled=close.disabled=true; body.inert=true;
    why.textContent="Saving…";
    let result;
    try {
      if (inCamera()) {
        result=await post("/ads/api/shot/blocking",{name,id:shot.id,set_frame:{...frameKey,
          ratio:info.ratio,previous:info.blocking,frame:rect()}});
      } else {
        const full=h("canvas",{width:original.naturalWidth,height:original.naturalHeight});
        paint(full,original,s,0,field,atlas);
        const png=full.toDataURL("image/png").split(",")[1];
        if (!png) throw new Error("The picture is too large for this browser.");
        result=await post("/ads/api/library/set_look",{name,id:origin.id,sha:plate.sha256,settings:s,label:label.value,png});
      }
    } catch (e) {
      busy=false; save.disabled=close.disabled=false; body.inert=false;
      why.textContent=e.bare ? "Restart the Studio service to enable Set Studio." : e.message;
      return;
    }
    const keep = inCamera() ? JSON.stringify(s)!==JSON.stringify(saved?.settings || freshLook()) :
      info && JSON.stringify(cam)!==JSON.stringify(camera(info.ratio,info.proposal?.frame));
    if (!keep) d.remove();
    else {
      if (inCamera()) { info.blocking=info.proposal=result.blocking; tab="Light"; }
      else { tab="Camera"; s=clone(saved?.settings || freshLook()); }
      busy=false; close.disabled=false; body.inert=false; compare=throughCamera=false; refresh();
    }
    if (S.name !== name) return;
    try {
      await reload();
      if (result.item && !keep) ctx.select("item",result.item);
      toast(result.item ? "Draft saved in the Library. Review it before assigning it." : "Framing saved for " + shot.id);
    } catch { toast("Saved. Reopen the project to refresh the view.","bad"); }
  }
  refresh();
  if (s.depth) measure(false);
  original.src=media(plate.file);
  if (used!==original) used.src=media(version.file);
  Promise.all([original.decode(),used.decode()]).then(() => {ready=true;refresh();})
    .catch(() => {caption.textContent="Unable to open the full-size location. Check the Library file.";});
  if (shot) get("/ads/api/shot/set_frame?" + new URLSearchParams(frameKey)).then(r => {
    info=r; cam=camera(info.ratio,info.proposal?.frame); refresh();
  }).catch(e => {frameError=e.bare ? "Restart Studio to enable framing." : e.message; refresh();});
}
