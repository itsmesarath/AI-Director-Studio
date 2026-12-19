import {h,btn} from "./ui.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const label=text=>h("span",{cls:"art-kicker"},text);
const note=text=>h("small",{},text);
const bounds={hands:[10,37,90,64],footwear:[10,70,90,100],wardrobe:[10,13,90,51],neutral:[22,0,78,30]};
const groups=[["Angles","front","profile","back"],["Expressions","neutral","smile","concern"],["Details","wardrobe","hands","footwear"]];

export function characterIdentity(ctx,character){
  const {S}=ctx,p=S.data.project,visit=S.visit,name=S.name;
  const people=Object.values(p.library).filter(x=>x.kind==="person"&&!x.turnaround&&x.approved);
  const panel=box("art-board ci-studio ads-scroll");
  const status=h("small",{cls:"grow",role:"status"});
  const automatic=h("input",{type:"checkbox",checked:true});
  const run=btn("Render views",{main:true,disabled:true,onclick:()=>change("render",{views:[...selected],verify:automatic.checked,confirm:"RENDER_CHARACTER_VIEWS"})});
  const pause=btn("Pause after view",{onclick:()=>change("pause")});
  pause.hidden=true;
  const close=btn("Close",{onclick:()=>{clearTimeout(timer);modal.remove();}});
  const modal=ctx.dialog("Character Identity",panel,[status,close,pause,run],{stay:true});
  if(!people.length||character&&!people.some(it=>it.id===character)){
    status.textContent="Approve "+(p.library[character]?.name||"a character")+" in Library first.";
    return;
  }
  let id=character||people[0].id,data,pending=false,timer,selected=new Set(),versions={},serial=0;
  const here=()=>modal.isConnected&&S.name===name&&S.visit===visit&&S.data?.project?.created===p.created;
  const api=(op,fields={})=>ctx.post("/ads/api/director/identity",{name,created:p.created,id,op,...fields});
  const picture=(file,alt,w=420)=>h("img",{src:ctx.media(file,w),alt});
  function ready(){
    const job=data?.job||{};
    pause.hidden=!job.running;
    pause.disabled=pending||job.pause;
    run.hidden=!!job.running;
    run.disabled=pending||data?.busy||data?.locked||!data?.available||!selected.size;
    run.textContent=selected.size?"Render "+selected.size+(selected.size===1?" view":" views"):"Render views";
    panel.inert=pending;
  }
  async function change(op,fields){
    if(!here()||pending||!data)return;
    pending=true;serial++;clearTimeout(timer);ready();
    const {rev,n,sha256}=data;
    try{
      await api(op,{rev,n,sha256,...fields});
      if(op==="render"||op==="experiment"){selected.clear();versions={};}
      if(op==="crop"){delete versions[fields.view];selected.delete(fields.view);}
      if(here())await load(false);
    }catch(e){if(here())status.textContent=e.message;}
    finally{pending=false;ready();}
  }
  async function load(initial){
    if(!here())return;
    const owner=id,token=++serial;
    clearTimeout(timer);
    try{
      const card=await api("card");
      if(!here()||owner!==id||token!==serial)return;
      if(initial){
        versions={};
        const missing=card.rows.filter(r=>!r.versions.length);
        const recommended=missing.filter(r=>r.shots.length);
        selected=new Set((recommended.length?recommended:missing.filter(r=>["profile","back","neutral"].includes(r.key))).map(r=>r.key));
      }
      const changed=data?.rev!==card.rev||data?.job.running!==card.job.running||data?.busy!==card.busy;
      data=card;
      if(changed||initial)draw();
      const j=data.job;
      status.textContent=j.running?(j.pause?"Pausing after this view":j.message)+" · "+j.done+"/"+j.total:
        data.busy?"Another character is rendering.":data.locked?"Unlock this character in Library to make changes.":
        j.error?j.message:!data.available?"Enable Ideogram 4.6 Dev in Model Center to render.":
        "Only approved views can guide new stills.";
      ready();
      if(data.busy)timer=setTimeout(()=>load(false),3200);
      else if(S.data.project.rev!==data.rev)await ctx.reload();
    }catch(e){if(here()&&token===serial){status.textContent=e.message;data=null;panel.replaceChildren(btn("Refresh views",{onclick:()=>load(true)}));ready();}}
  }
  function crop(row){
    const values=[...bounds[row.key]];
    const edge=h("div",{cls:"ci-edge"});
    const inputs=["Left","Top","Right","Bottom"].map((side,i)=>{
      const field=h("input",{type:"range",min:0,max:100,value:values[i],"aria-label":side,oninput:()=>{
        values[i]=i<2?Math.min(+field.value,values[i+2]-4):Math.max(+field.value,values[i-2]+4);
        field.value=values[i];paint();
      }});
      return h("label",{cls:"ci-stack"},side,field);
    });
    function paint(){
      const [l,t,r,b]=values;
      edge.style.inset=t+"% "+(100-r)+"% "+(100-b)+"% "+l+"%";
    }
    paint();
    const body=box("art-board ads-scroll",box("ci-compare",box("ci-frame",picture(data.source,data.title,1200),edge),
      box("ci-stack",label(row.title),note("Adjust the edges to keep the original pixels. This creates a draft without using the image engine."),inputs)));
    const pop=ctx.dialog("Portrait detail",body,[btn("Cancel",{onclick:()=>pop.remove()}),
      btn("Save detail draft",{main:true,onclick:()=>{
        const [l,t,r,b]=values;
        pop.remove();change("crop",{view:row.key,region:[l/100,t/100,(r-l)/100,(b-t)/100]});
      }})],{stay:true});
  }
  const stamp=(row,v)=>({view:row.key,version:v.n,view_sha:v.sha256});
  function preview(row,v){
    const trial=v?.experiment;
    const original=trial&&row.versions.find(x=>x.n===trial.baseline&&x.sha256===trial.sha);
    const frozen=data.busy||data.locked;
    const invoke=(op,fields={})=>{pop.remove();change(op,{...stamp(row,v),...fields});};
    const compare=box("ci-compare"+(original?" ci-trio":""),
      box("ci-stack",label("Approved portrait"),picture(data.source,data.title,1200)),
      original?box("ci-stack",label("Before · v"+original.n),picture(original.file,"Before",1200)):null,
      box("ci-stack",label((original?"After":row.title)+(v?" · v"+v.n:"")),v?picture(v.file,row.title,1200):note("Select this view to render a draft.")));
    const sheet=box("art-board ci-check ads-scroll",compare);
    if(original){
      sheet.append(box("art-section ci-stack",label("Prompt test · same seed "+v.seed+" · "+trial.trait),
        h("strong",{},v.comparison),h("p",{cls:"t-body"},"Added instruction — "+trial.instruction),
        original.review?.checks?.[trial.trait]?note("Before · "+original.review.checks[trial.trait].observation):null,
        v.review?.checks?.[trial.trait]?note("After · "+v.review.checks[trial.trait].observation):null,
        note("Compare the whole image too. The AI suggests future tests. Your ratings control what carries into new renders."),
        data.paused?note("Learning paused"):box("dc-row",note("How did the change work?"),
          ["better","same","worse"].map(outcome=>btn(({better:"Better",same:"Same",worse:"Worse"})[outcome],
            {main:trial.outcome===outcome,disabled:frozen,onclick:()=>invoke("rate",{outcome})}))),
        trial.outcome?box("dc-row",note("Recorded as "+trial.outcome),btn("Forget result",{quiet:true,disabled:frozen,onclick:()=>invoke("rate",{outcome:"forget"})})):null));
    }
    const findings=v?.review?.checks;
    if(findings){
      sheet.append(box("ci-stack",box("art-row",label("Identity check · "+v.status),note(v.review.model)),
        box("ci-findings",row.options.map(({trait,title})=>{
          const item=findings[trait];
          return item?box("ci-finding "+item.status,h("strong",{},title+" · "+item.status),note(item.observation)):null;
        })),note("These are local AI observations. Check hands, hidden details and accessory placement yourself.")));
    }
    if(v&&!v.region&&!data.paused){
      const select=h("select",{"aria-label":"Detail to improve"},row.options.map(x=>h("option",{value:x.trait},x.title)));
      const instruction=h("textarea",{rows:3,maxlength:320,"aria-label":"One prompt change"});
      select.value=["anatomy","accessories","wardrobe","footwear","design","proportions","framing"]
        .find(k=>findings?.[k]?.status==="mismatch")||row.options.find(x=>findings?.[x.trait]?.status==="unclear")?.trait||row.options[0].trait;
      const suggest=()=>{
        const proposed=row.options.find(x=>x.trait===select.value).instruction;
        instruction.value=v.prompt.includes(proposed)?"":proposed;
        instruction.placeholder="This draft already uses the suggested correction. Enter a different instruction.";
      };
      select.addEventListener("change",suggest);suggest();
      const test=btn("Render same-seed test",{disabled:frozen||!data.available,onclick:()=>invoke("experiment",{
        views:[row.key],confirm:"RENDER_CHARACTER_VIEWS",trait:select.value,instruction:instruction.value,verify:automatic.checked})});
      sheet.append(box("art-section ci-stack",box("art-row",label("Test one prompt change"),select),instruction,
        note("Keeps the original portrait, seed and base prompt. Better ratings teach this view. Built-in corrections can guide matching film shots. Custom text stays with this view."),
        box("art-row",note("Ideogram 4.6 Dev · one new draft"),test)));
    }
    if(row.shots.length)sheet.append(note("Potential matches · "+row.shots.join("  ")));
    sheet.append(v?.region?note("Exact crop from the approved portrait."):h("details",{},h("summary",{},"Ideogram prompt"),h("p",{cls:"t-body"},v?.prompt||row.prompt)));
    const actions=[btn("Back to views",{onclick:()=>pop.remove()})];
    if(v&&data.can_verify)actions.push(btn(findings?"Check again":"Verify view",{disabled:frozen,onclick:()=>invoke("verify")}));
    if(v&&row.approved!==v.n&&["Unclear","Mismatch"].includes(v.status))
      actions.push(btn("Approve despite warning",{disabled:frozen,onclick:()=>invoke("approve",{reviewed:v.sha256})}));
    const pop=ctx.dialog(data.title+"  /  "+row.title,sheet,actions,{stay:true});
  }
  function tile(row){
    const v=row.versions.find(x=>x.n===versions[row.key])||row.versions.at(-1);
    const approved=v&&row.approved===v.n;
    const toggle=h("input",{type:"checkbox",checked:selected.has(row.key),disabled:data.busy||data.locked,
      onchange:()=>{if(toggle.checked)selected.add(row.key);else selected.delete(row.key);ready();}});
    const picker=row.versions.length>1?h("select",{"aria-label":row.title+" version",onchange:e=>{
      versions[row.key]=Number(e.target.value);draw();
    }},row.versions.map(x=>h("option",{value:x.n,selected:v.n===x.n},"v"+x.n+(row.approved===x.n?" ✓":"")))):null;
    const warning=!approved&&["Mismatch","Unclear"].includes(v?.status);
    const action=v?btn(approved?"Unlink":warning?"Review":"Approve",{quiet:true,disabled:data.busy||data.locked,
      onclick:()=>warning?preview(row,v):change(approved?"unlink":"approve",stamp(row,v))}):null;
    return box("ci-tile"+(approved?" ci-approved":""),box("art-row",h("label",{cls:"ci-choice"},toggle,row.title),picker),
      h("button",{cls:"ci-preview",title:"Compare "+row.title+" with portrait",onclick:()=>preview(row,v)},
        v?picture(v.file,row.title):note("View prompt"),approved?h("span",{},"Approved"):null),
      box("art-row",note(row.shots.length?row.shots.slice(0,2).join(" · ")+(row.shots.length>2?" +"+(row.shots.length-2):""):v?.region?"Crop":v?"v"+v.n:"No draft"),action),
      bounds[row.key]?btn("Crop portrait",{quiet:true,disabled:data.busy||data.locked,onclick:()=>crop(row)}):null,
      v?h("button",{cls:"ci-verdict "+v.status,onclick:()=>preview(row,v)},v.status+" · "+(v.experiment?"Compare test":"Inspect")):null);
  }
  function draw(){
    const y=panel.scrollTop;
    const picker=h("select",{"aria-label":"Character",disabled:data.busy,onchange:e=>{
      id=e.target.value;data=null;panel.replaceChildren(note("Opening portrait…"));ready();load(true);
    }},people.map(it=>h("option",{value:it.id,selected:id===it.id},it.name)));
    const count=data.rows.filter(r=>r.approved).length;
    const aside=box("ci-source ci-stack",label("Ideogram 4.6 Dev"),picker,
      picture(data.source,data.title,640),box("art-row",h("strong",{},"Portrait · v"+data.n),note("Approved")),
      h("progress",{value:count,max:data.rows.length,"aria-label":"Approved views"}),
      note(count+" of "+data.rows.length+" views approved"),
      note("Each view starts from this portrait. Choose a tile to compare it. Check a box to render a new draft."),
      note("Shot numbers suggest matches. A view joins its portrait only when there’s room for both."));
    const unchecked=data.rows.filter(r=>r.versions.at(-1)?.status==="Unchecked").length;
    const learned=data.rows.flatMap(r=>r.lessons.map(x=>r.title+" · "+x.trait+" · "+x.wins+"/"+x.total+" better"));
    automatic.disabled=!data.can_verify||data.busy;
    if(!data.can_verify)automatic.checked=false;
    aside.append(label("Local verification"),h("label",{cls:"ci-choice"},automatic,"Check after render"),
      btn("Verify latest ("+unchecked+")",{disabled:data.busy||data.locked||!data.can_verify||!unchecked,onclick:()=>change("verify")}),
      label("Ideogram learning"),note(data.paused?"Paused in continuity settings":learned.length?learned.join(" • "):"Open a draft to test one change. Rate the result to teach the Director."));
    const work=box("ci-stack",box("art-row",label("Reference views"),
      box("dc-row",btn("Select missing",{quiet:true,disabled:data.busy||data.locked,onclick:()=>{
        selected=new Set(data.rows.filter(r=>!r.versions.length).map(r=>r.key));draw();
      }}),btn("Clear",{quiet:true,onclick:()=>{selected.clear();draw();}}))));
    for(const [title,...keys] of groups){
      const rows=data.rows.filter(r=>keys.includes(r.key));
      if(rows.length)work.append(box("ci-group",label(title),box("ci-grid",rows.map(tile))));
    }
    panel.replaceChildren(box("ci-layout",aside,work));
    panel.scrollTop=y;ready();
  }
  status.textContent="Opening portrait…";
  load(true);
}
