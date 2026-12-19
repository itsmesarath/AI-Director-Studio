import {h,btn,icon} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const hint=t=>h("small",{},t);
const opt=(value,text)=>h("option",{value},text);
const select=label=>h("select",{"aria-label":label,title:label});

export function inspectionControls(S,input,update){
  const {project:p,connections={},spans={}}=S.data;
  const ids=(p.scenes||[]).flatMap(sc=>sc.shots).filter(id=>{
    const sh=p.shots[id];
    return sh?.kept||sh?.still?.versions?.length||sh?.takes?.some(t=>t.status==="draft");
  });
  if(!ids.length)return null;
  let active=false,reporting=false;
  const shot=select("Shot to inspect"),source=select("Visual source"),compare=select("Compare with");
  const frame=h("input",{type:"number",step:1,"aria-label":"Source frame number"});
  const range=hint("");
  const numbers=box("dv-number",frame,range);
  const field=(title,el)=>h("label",{},hint(title),box("ads-select",el,icon("down",14)));
  const focus=select("Magnify detail");
  for(const [key,label] of [["auto","Automatic"],["hand","Hands"],["face","Face"],["shirt","Clothing"],["boot","Boots"],
    ["umbrella","Umbrella"],["person","Proportions"],["reference","Linked item"],["off","Off"]])
    focus.append(opt(key,label));
  const alternate=select("Cross-check with");
  const magnify=field("Magnify",focus),cross=field("Cross-check with",alternate);
  const fields=box("dv-fields",field("Shot",shot),field("Source",source),field("Compare with",compare),magnify,numbers);
  let team=false;
  function panelOptions(){
    alternate.replaceChildren(opt("","Off · Quick review"));
    alternate.value="";
    const others=(p.shots[shot.value]?.still?.versions||[]).filter(v=>v.status!=="rejected"&&String(v.n)!==source.value);
    if(team&&active&&!reporting&&Number(source.value)>0&&others.length&&(connections[shot.value]||[]).some(x=>x.file)){
      for(const v of others.reverse())alternate.append(opt(String(v.n),"Still v"+v.n+(v.n===p.shots[shot.value].still.approved?" · Approved":" · Draft")));
      fields.append(cross);
    }else cross.remove();
    focus.disabled=false;
  }
  alternate.addEventListener("change",()=>{
    const refs=(connections[shot.value]||[]).filter(x=>x.file);
    if(alternate.value&&!compare.value&&refs.length===1)compare.value="item:"+refs[0].id;
    update(alternate.value?"Choose a Library reference under Compare with. Two independent reviews may take a few minutes.":"");
  });
  const toggle=btn("Inspect frames",{icon:"image",onclick:()=>set(!active)});
  const report=btn("Report issue",{icon:"pen",onclick:()=>set(false,null,!reporting)});
  const normal=input.getAttribute("placeholder");
  for(const id of ids)shot.append(opt(id,id+" · "+(p.shots[id].title||"Untitled")));
  function pickFrame(){
    const span=spans[shot.value];
    numbers.hidden=source.value!=="frame";
    if(!numbers.hidden){
      frame.min=span.in_f;frame.max=span.out_f-1;
      frame.value=String(Math.floor((span.in_f+span.out_f-1)/2));
      range.textContent="Source frame "+span.in_f+"–"+(span.out_f-1);
    }
  }
  function choose(id){
    shot.value=id;
    const sh=p.shots[id],versions=sh.still?.versions||[];
    source.replaceChildren();
    if(reporting){
      for(const t of [...(sh.takes||[])].reverse())if(t.status==="draft"||t.n===sh.kept)
        source.append(opt("take:"+t.n,"Take "+t.n+(t.n===sh.kept?" · Kept":" · Draft")));
    }else if(sh.kept){
      source.append(opt("clip","Take "+sh.kept+" · Start, mid, end"));
      if(spans[id])source.append(opt("frame","Take "+sh.kept+" · One frame"));
    }
    for(const v of [...versions].reverse())if(!reporting||v.status!=="rejected")
      source.append(opt(String(v.n),"Still v"+v.n+(v.n===sh.still.approved?" · Approved":" · Draft")));
    if(reporting&&versions.length)source.value=String(sh.still.approved??versions.at(-1).n);
    else if(!reporting)source.value=sh.kept?"clip":String(sh.still?.approved??versions.at(-1)?.n??"");
    compare.replaceChildren(opt("","No comparison"));
    for(const ref of connections[id]||[]){
      if(ref.file)compare.append(opt("item:"+ref.id,"Library · "+ref.name));
    }
    const order=p.scenes.flatMap(sc=>sc.shots),previous=order[order.indexOf(id)-1];
    for(const other of ids){
      const o=p.shots[other];
      if(other!==id&&(o.kept||o.still?.approved))
        compare.append(opt("shot:"+other,other+(o.kept?" · Exit":" · Still")+(other===previous?" · Previous":"")+" · "+o.title));
    }
    compare.value="";pickFrame();panelOptions();
  }
  function set(on,id,issue=false,version=null,kind="still"){
    active=on;reporting=issue;
    if(on||issue){
      const mentioned=input.value.toUpperCase().match(/\bS\d+\b/g)||[];
      choose([id,...mentioned,S.desk?.id,ids[0]].find(k=>ids.includes(k)));
      if(issue&&version)source.value=kind==="clip"?"take:"+version:String(version);
    }
    toggle.setAttribute("aria-pressed",String(on));
    report.setAttribute("aria-pressed",String(issue));
    fields.hidden=!on&&!issue;
    fields.classList.toggle("dv-report",issue);
    input.placeholder=issue?"What is wrong and what should it look like?":on?"Ask about the selected images or send for a continuity check…":normal;
    update();input.focus();
  }
  function request(){
    if(reporting){
      if(!input.value.trim()||!source.value)throw new Error("Choose a version and describe the problem.");
      const clip=source.value.startsWith("take:");
      return {shot:shot.value,source:clip?"clip":"still",version:Number(source.value.replace("take:",""))};
    }
    if(!active)return null;
    if(!source.value)throw new Error("Select an opening still or a kept take.");
    const id=shot.value,one=source.value==="frame",clip=one||source.value==="clip";
    const absent=(input.value.toUpperCase().match(/\bS\d+\b/g)||[]).find(k=>k!==id&&"shot:"+k!==compare.value);
    if(absent)throw new Error("Select "+absent+" as the shot or comparison to include its images.");
    if(team&&!clip&&alternate.value){
      if(!compare.value.startsWith("item:"))throw new Error("Choose a linked Library reference under Compare with.");
      return {shot:id,source:"still",version:Number(source.value),alternate:Number(alternate.value),compare:compare.value};
    }
    if(focus.value==="reference"&&!compare.value.startsWith("item:"))throw new Error("Choose a Library item to magnify.");
    const result={shot:id,source:clip?"clip":"still",version:clip?p.shots[id].kept:Number(source.value),compare:compare.value,focus:focus.value};
    if(one){
      const span=spans[id],n=Number(frame.value);
      if(!frame.value.trim()||!Number.isInteger(n)||n<span.in_f||n>=span.out_f)
        throw new Error("Choose a frame inside the displayed range.");
      result.frame=n;
    }
    return result;
  }
  shot.addEventListener("change",()=>choose(shot.value));
  input.addEventListener("input",()=>{
    if(!active&&!reporting)return;
    const mentions=[...new Set(Array.from(input.value.toUpperCase().matchAll(/\b(?:S|SHOT\s*#?\s*)(\d+)\b/g),m=>"S"+m[1].padStart(2,"0")))];
    if(mentions.length===1&&ids.includes(mentions[0])&&mentions[0]!==shot.value&&"shot:"+mentions[0]!==compare.value)
      choose(mentions[0]);
    if(reporting){
      const m=input.value.match(/\b(take|version|v)\s*#?\s*(\d+)\b/i);
      if(m)source.value=(m[1].toLowerCase()==="take"?"take:":"")+Number(m[2]);
    }
  });
  source.addEventListener("change",()=>{pickFrame();panelOptions();});
  fields.hidden=true;
  return {toggle,report,fields,request,has:id=>ids.includes(id),enable:id=>set(true,id),
    correcting:()=>reporting,correct:(id,n,kind)=>set(false,id,true,n,kind),reset:()=>set(false),
    team:on=>{if(team!==on){team=on;panelOptions();}},
    active:()=>active,lock:value=>{
      for(const el of [toggle,report,shot,source,compare,alternate,frame])el.disabled=value;
      focus.disabled=value||!!alternate.value;
    }};
}

function reviewer(row){
  if(row.error)return hint(row.model+" · "+row.error);
  const choice=typeof row.pick==="number"?"Prefers v"+row.pick:row.pick==="tie"?"Tie":"Uncertain";
  return h("details",{},h("summary",{},row.model+" · "+choice),
    box("dc-evidence",row.views.map((text,i)=>h("p",{},(i?"B":"A")+" · v"+row.order[i]+" — "+text)),
      row.raw_pick?hint("Initial choice v"+row.raw_pick+" set aside because the observations did not distinguish the versions."):null,
      h("p",{},row.difference),hint("Limit · "+row.limit)));
}

function evidenceDetails(panel,labels,images){
  const ev=panel.evidence;
  if(!ev)return null;
  const titles=panel.versions.map(n=>"v"+n).concat("Library");
  const measures=h("div",{style:{display:"grid",gap:"8px",minWidth:"0"}});
  const line=(title,cells)=>box("dc-evidence",hint(title),
    h("div",{style:{display:"grid",gridTemplateColumns:"repeat(3,minmax(0,1fr))",gap:"6px"}},
      cells.map((v,i)=>h("div",{},hint(titles[i]),v))));
  for(const row of ev.metrics){
    measures.append(line(row.label,row.values.map(v=>v==null?"—":v.toFixed(1)+row.unit)));
  }
  for(const row of ev.colors){
    measures.append(line(row.label+" · Median RGB",row.rgb.map((v,i)=>
      h("div",{},h("div",{style:{height:"14px",borderRadius:"4px",backgroundColor:"rgb("+v.join(",")+")"}}),
        hint(v.join(" ")),i<2?hint("Gap "+row.distance[i].toFixed(1)):null))));
  }
  if(ev.colors.length)measures.append(hint("Gap is the average channel difference from the Library color on a 0–255 scale."));
  const n=ev.zones.length;
  const checks=new Map();
  for(const c of ev.checks)checks.set(c.detail,[...(checks.get(c.detail)||[]),c.model]);
  const primary=Math.max(0,ev.zones.findIndex(zone=>ev.checks.some(c=>c.label===zone.label)));
  const pairs=ev.zones.map((zone,i)=>{
    const preview=box("dv-strip");
    preview.style.gridTemplateColumns="repeat(2,minmax(0,1fr))";
    for(const index of [3+i,3+n+i]){
      if(!images?.[index])continue;
      const img=h("img",{src:"data:image/jpeg;base64,"+images[index],alt:labels[index],
        style:{height:"auto",maxHeight:"45vh"}});
      const zoom=h("button",{type:"button","aria-expanded":"false",onclick:()=>{
        const large=!zoom.classList.contains("is-large");
        for(const other of preview.querySelectorAll("button")){
          other.classList.remove("is-large");other.setAttribute("aria-expanded","false");
        }
        if(large){zoom.classList.add("is-large");zoom.setAttribute("aria-expanded","true");}
      }},img,hint(labels[index]));
      preview.append(zoom);
    }
    return h("details",{open:i===primary,style:{width:"100%"}},h("summary",{},zone.label+(zone.changed==null?"":" · "+zone.changed.toFixed(1)+"% changed")),
      images?preview:hint("Run the cross-check again to see the crops."));
  });
  return h("details",{open:ev.checks.length>0,style:{minWidth:"0"}},h("summary",{},"Pixel evidence"+(ev.checks.length?" · Check reviewer claims":"")),
    box("dc-evidence",[...checks].map(([detail,models])=>h("p",{},models.join(" and ")+" · "+detail)),pairs,
      hint(ev.note),ev.metrics.length?h("details",{},h("summary",{},"Measurements and colors"),measures):null));
}

function criticDetails(card){
  const m=card.memory;
  const summary=!m?null:m.paused?"Visual learning paused":m.shared?"Studio priorities · "+m.priorities.map(p=>p.label).join(" / "):!m.count?"No visual preferences for this design yet":
    "Learned from "+m.shots.join(", ")+(m.priorities.length?" · "+m.priorities.map(p=>p.label).join(" / "):" · Version preferences only");
  return box("dv-result",summary?hint(summary):null,card.rows.map(row=>{
    const state=row.excluded?"Excluded":row.flags.length?"Check edges or texture":row.misses?"Outside target":"Within target";
    return h("details",{},h("summary",{},"v"+row.n+" · "+state),
      box("dc-evidence",row.flags.map(t=>h("p",{},t)),
        row.preference?hint(row.preference==="prefer"?"Marked as preferred":"Marked to avoid"):null,
        row.penalty?hint("Learned penalty · "+row.penalty+" added to normalized error "+row.error):null,
        row.values.map(v=>hint(v.label+" · "+v.value.join(", ")+" → "+v.target.join(", ")+" ± "+v.tolerance+" "+(v.unit||""))),
        row.areas.map(a=>hint(a.label+" · Texture "+a.texture+(a.gaps==null?"":" · Gaps "+a.gaps+"% · Split band "+a.splits+"% · Edge jumps "+a.steps))),
        hint(row.parent?"Compared with v"+row.parent+" · "+row.locked.toLocaleString()+" protected pixels unchanged":"Source for this comparison")));
  }),...(card.concerns||[]).map(t=>h("p",{},t)),
    hint("The visual check compares the top two crops in reverse order on its second pass. Review the full frame for anatomy and framing."),
    card.reviews.map(reviewer));
}

export function evidenceStrip(r,images){
  const verdict={concern:"Possible mismatch",consistent:"Looks consistent",uncertain:"Check manually"}[r.verdict];
  const strip=box("dv-strip");
  const main=r.panel?.evidence?r.labels.slice(0,3):r.labels;
  for(const [i,label] of main.entries()){
    if(!images?.[i])continue;
    const thumb=h("img",{src:"data:image/jpeg;base64,"+images[i],alt:label});
    const b=h("button",{type:"button",title:label,"aria-expanded":"false",onclick:()=>{
      const enlarge=!b.classList.contains("is-large");
      for(const el of strip.querySelectorAll("button")){el.classList.remove("is-large");el.setAttribute("aria-expanded","false");}
      if(enlarge){b.classList.add("is-large");b.setAttribute("aria-expanded","true");}
      b.scrollIntoView?.({block:"nearest"});
    }},thumb,hint((i+1)+" · "+label));
    strip.append(b);
  }
  const panel=r.panel;
    return box("dv-result",h("strong",{},r.shot+" · "+(r.critic?"Repair comparison":panel?"Version cross-check":verdict)),
    images?strip:hint(main.join("  /  ")),
      r.critic?criticDetails(r.critic):null,
    panel?hint(panel.changed==null?"Different frame sizes. Pixel comparison unavailable.":
      panel.changed+"% of pixels differ by more than 12 of 255 in at least one channel."):null,
    panel?evidenceDetails(panel,r.labels,images):null,
    panel?panel.reviews.map(reviewer):null,
    r.detail_note?hint(r.detail_note):null,
    r.reference_note?h("details",{},h("summary",{},"Separate reference check"),hint(r.reference_note)):null,
    hint(r.hands?"Check fingers and grip manually. Overlap can hide digits and mislead the model.":
      "Review applies only to the sampled images. No approvals changed."));
}

export function inspectionActions(r,go){
  if(r.panel)return box("dc-row",r.panel.versions.map(n=>btn("Open still v"+n,
    {onclick:()=>go("shot",r.shot,{version:n})})));
  const clip=r.source==="clip";
  return box("dc-decision",
    r.repair?box("dc-evidence",h("strong",{cls:"dc-tag"},"Suggested correction"),h("p",{},r.repair)):null,
    box("dc-row",btn(clip?"Review take":"Open still v"+r.version,{onclick:()=>go(clip?"reviewTake":"shot",r.shot,{version:r.version})}),
      r.verdict!=="consistent"?btn(r.repair?(clip?"Prepare motion revision":"Prepare still edit"):(clip?"Edit direction":"Edit still"),{main:!!r.repair,onclick:()=>{
        if(clip)go("motion",r.shot,{text:r.repair||""});
        else go("stillEdit",r.shot,{version:r.version,idea:{text:r.repair||"",refs:r.reference?[r.reference]:[],detail:false}});
      }}):null));
}
