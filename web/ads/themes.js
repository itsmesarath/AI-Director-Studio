import {h, icon, btn} from "./ui.js";

// A design pairs its palette with its workspace, navigation and menu layout.
// Persist stable names only. These preferences belong to the desktop profile.
export const designs = [
  ["ember", "Ember", "Three-frame review", ""],
  ["paper", "Paper & Ink", "Editorial workspace", "light top vertical draw"],
  ["aurora", "Aurora", "Floating glass panels", "wide glass tilemenu"],
  ["signal", "Signal", "Compact contact sheet", "solo"],
  ["spotlight", "Spotlight", "Screening room", "glass tilemenu"],
  ["gallery", "Gallery", "Storyboard wall", "light wide"],
  ["nocturne", "Nocturne", "Widescreen cinema", "top draw"],
  ["blueprint", "Blueprint", "Left-hand inspector", "vertical solo two"],
  ["dossier", "Dossier", "Cast and props", "light solo"],
  ["tide", "Tide", "Continuity workspace", "top two"]
].map(([id,name,description,layout])=>({id,name,description,layout,mode:layout.includes("light")?"paper":"dark"}));

const key="ads.design";
export function savedDesign() {
  try {
    const saved=localStorage.getItem(key);
    return designs.find(d=>d.id===saved) || designs.find(d=>d.id===(localStorage.getItem("ads.lights")==="on"?"paper":"ember"));
  } catch { return designs[0]; }
}

export function applyDesign(S,design) {
  S.design=design.id;
  S.theme=design.mode;
  S.root.setAttribute("data-theme",design.mode);
  S.root.setAttribute("data-design",design.id);
  S.root.setAttribute("data-layout",design.layout);
}

// Build miniatures with the open film's own stills. No user media ships with a theme.
function miniature(design,images) {
  const block=(cls,...kids)=>h("span",{cls},...kids);
  const frame=i=>images.length?h("img",{src:images[i%images.length],alt:"",decoding:"async"}):block("tp-placeholder",icon("image",12));
  const row=(n,fn)=>Array.from({length:n},(_,i)=>fn(i));
  const sequence=block("tp-reel",row(12,frame));
  const screen=block("tp-screen",frame(0),frame(1),frame(2));
  const side=block("tp-side",block("tp-heading"),block("tp-lines"),block("tp-refs",row(3,frame)),block("tp-action"));
  return h("span",{cls:"tp-space","aria-hidden":"true","data-design":design.id,"data-layout":design.layout},
    block("tp-header",icon("aperture",10),block("tp-heading"),block("tp-action")),
    block("tp-nav",row(5,()=>h("i"))),
    block("tp-main",screen,sequence,side,...(["dossier","tide"].includes(design.id)?[block("tp-cast",row(4,frame))]:[])));
}

export function chooseDesign(ctx,images) {
  const {S}=ctx;
  if(S.root.querySelector(".theme-dialog")) return;
  const close=()=>box.close();
  function select(design) {
    close();
    if(design.id===S.design) return;
    applyDesign(S,design);
    if(S.desk) {S.desk.viewer=false;S.desk.panel=S.desk.tab==="edit";}
    try { localStorage.setItem(key,design.id); }
    catch { ctx.toast("Theme changed for this session. Local preferences are unavailable.","info"); }
    // Leave form controls and unsaved edits on other pages in place.
    if(S.page==="studio") ctx.renderWork();
    const rail=S.root.querySelector(".ads-rail");
    if(rail) rail.setAttribute("aria-orientation",horizontal(S)?"horizontal":"vertical");
  }
  const cards=designs.map(d=>h("button",{type:"button",cls:"tp-card","aria-label":d.name,
    "aria-pressed":String(d.id===S.design),onclick:()=>select(d)},
    miniature(d,images),
    h("span",{cls:"tp-name"},h("b",{},d.name),d.id===S.design?icon("check",18):null),
    h("small",{},d.description)));
  const box=h("dialog",{cls:"theme-dialog","aria-labelledby":"tp-title",
    onclick:e=>{if(e.target===box) close();},
    onclose:()=>{box.remove();S.root?.querySelector('.ads-header [title="Themes"]')?.focus({preventScroll:true});}},
    h("div",{cls:"tp-content"},
      h("div",{cls:"tp-top"},h("div",{},h("h2",{id:"tp-title"},"Themes"),
        h("p",{},"Choose a layout, palette and menu for all projects.")),
        btn("",{title:"Close themes",icon:"x",quiet:true,onclick:close})),
      h("div",{cls:"tp-options"},cards)));
  S.root.append(box);
  box.showModal();
  const current=cards.find(c=>c.getAttribute("aria-pressed")==="true");
  current?.focus({preventScroll:true});
  current?.scrollIntoView({block:"nearest"});
}

export function horizontal(S) {
  return ["paper","nocturne","tide"].includes(S.design) ||
    (S.design==="spotlight" && S.page==="studio" && !!S.data?.project?.scenes?.length);
}
