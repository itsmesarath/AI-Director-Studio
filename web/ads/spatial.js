import {h,btn} from "./ui.js";
import {selection,agreement} from "./visual_intelligence.js";

const box=(cls,...kids)=>h("div",{cls},kids);
const row=(...kids)=>box("vi-row",kids);
const title=t=>h("strong",{},t);
const note=t=>h("small",{},t);
const pct=x=>(100*x).toFixed(1)+"%";
const colors=["#69f2db","#ffcf7e","#9dc2ff","#fd9cc3","#dac0ff"];
const opt=(k,s,v)=>h("option",{value:k,selected:v===k},s);

export function spatialPanel(ctx,sh,v,{back,repair,change}={}){
  const p=ctx.S.data.project;
  const stamp={name:p.name,created:p.created,rev:p.rev,id:sh.id,n:v?.n,sha:v?.sha256};
  const panel=box("vi-panel sp-panel"),stage=box("vi-stage"),tools=box("vi-row"),side=box("vi-side");
  const status=h("small",{role:"status","aria-live":"polite"});
  const grid=box("vi-grid",box("vi-screen",stage,tools),side);
  panel.append(row(back?btn("Back to scene",{quiet:true,onclick:back}):null,title(sh.id+"  /  "+sh.title),note(v?"Still "+v.n:"Planned frame")),grid,status);
  let data,plan,list,chosen,marks={},mode="observe",horizon=.45,guide=!v,prior=false;
  let saved=null,result=null,busy=false,picks=[],suggested=false,dirty=false,outlines=true;
  const ids=()=>Object.keys(marks);
  const subject=i=>list.find(r=>r.id===i);
  const color=i=>colors[list.findIndex(r=>r.id===i)%colors.length];
  const signal=t=>{status.textContent=t;};
  const update=()=>{dirty=true;result=null;signal("Unsaved measurements · Check the marked areas before saving.");};
  const action=(path,body)=>ctx.post("/ads/api/continuity/"+path,{...stamp,...body});
  async function run(text,fn){
    if(busy)return;
    busy=true;grid.inert=true;panel.setAttribute("aria-busy","true");signal(text);
    try{await fn();if(panel.isConnected)draw();}
    catch(e){signal(e.message||String(e));if(!data)side.replaceChildren(btn("Retry",{onclick:load}));}
    finally{busy=false;grid.inert=false;panel.removeAttribute("aria-busy");}
  }
  function load(){
    return run("Reading blocking and camera direction…",async()=>{
      data=await action("spatial",{action:"open"});
      plan=data.plan;list=plan.subjects;chosen=list[0]?.id;
      saved=data.saved?.key?data.saved:null;
      marks={...(saved?.marks||data.suggested||{})};
      suggested=!saved&&ids().length>0;
      if(saved){mode=saved.mode;horizon=saved.horizon;result=saved;}
      signal(suggested?"Suggested by screen position · Verify the names and outlines before measuring.":
        saved?"Saved measurements · This still version only.":v?"Choose a subject and drag a box around it.":"The guide shows planned positions. Render a still to measure it.");
    });
  }
  function find(){
    const r=subject(chosen),person=r.kind==="person";
    const query=person?"person":r.name.toLowerCase().replace(/[^\p{L}\p{N} -]/gu," ").slice(0,48);
    const item=!person&&ctx.S.data.connections?.[sh.id]?.some(x=>x.id===chosen&&x.file)?chosen:"";
    return run("Locating "+query+" with OWLv2 and Grounding DINO…",async()=>{
      const answer=await action("vision",{action:"detect",kind:"still",query,item});
      picks=answer.detections.slice().sort((a,b)=>Number(b.source==="grounding")-Number(a.source==="grounding"));
      signal(picks.length?"Choose a region for "+r.name+". Check the outline before measuring.":"No candidates found. Draw a box on the frame.");
    });
  }
  function check(what){
    return run("Checking the geometry…",async()=>{
      const answer=await action("spatial",{action:what,marks,mode,horizon,previous:saved?.key});
      if(!panel.isConnected)return;
      picks=[];suggested=false;
      if(what==="clear"){
        marks={};saved=result=null;dirty=false;signal("Saved measurements cleared. The film is unchanged.");
      }else{
        result=answer;
        if(what==="save"){saved=answer;dirty=false;}
        signal((what==="save"?"Saved for this version":"Preview only")+" · "+answer.findings.length+" checks to review");
      }
      if(what!=="check")change?.();
    });
  }
  function assign(rect){
    marks[chosen]=rect;picks=[];suggested=false;outlines=true;update();draw();
  }
  function picture(){
    const area=box("vi-area sp-area");
    if(v){
      const image=h("img",{src:"data:image/jpeg;base64,"+data.image,alt:"Still "+v.n,draggable:"false"});
      area.style.setProperty("--ratio",v.width/v.height);
      area.append(image);
    }else{
      area.style.setProperty("--ratio",({"16:9":16/9,"1:1":1})[p.aspect]||9/16);
      area.classList.add("sp-plan");
    }
    const rectangle=(id,[x,y,w,height],cls="",text="")=>h("div",{cls:"sp-rect "+cls+(y>.08?" sp-above":"")+(x>.62?" sp-right":""),
      style:{left:pct(x),top:pct(y),width:pct(w),height:pct(height),color:color(id)}},text?h("span",{},text):null);
    if(guide)for(const r of list){
      const b=r.guide;
      if(!b)continue;
      const square=b.h/((v?v.width/v.height:({"16:9":16/9,"1:1":1})[p.aspect])||9/16);
      const width=r.kind==="person" ? .03 : square;
      area.append(rectangle(r.id,[b.x-width/2,b.y-b.h,width,b.h],"sp-guide",r.name));
    }
    if(prior)for(const [id,b] of Object.entries(data.prior||{})){
      if(subject(id))area.append(rectangle(id,b,"sp-prior",plan.previous));
    }
    if(mode==="floor")area.append(h("span",{cls:"sp-horizon",style:{top:pct(horizon)}},"Horizon"));
    if(outlines)for(const [id,b] of Object.entries(marks))area.append(rectangle(id,b,id===chosen?"sp-active":"",subject(id)?.name));
    if(picks.length)area.append(rectangle(chosen,picks[0].box,"sp-candidate","1"));
    if(v&&chosen){
      let origin;
      const point=e=>{
        const b=area.getBoundingClientRect();
        return [(e.clientX-b.left)/b.width,(e.clientY-b.top)/b.height];
      };
      area.onpointerdown=e=>{
        if(e.button!==0||!e.isPrimary)return;
        area.setPointerCapture(e.pointerId);origin=point(e);
      };
      area.onpointermove=e=>{
        if(!origin||!e.isPrimary)return;
        area.querySelector(".sp-drag")?.remove();
        area.append(rectangle(chosen,selection(origin,point(e)),"sp-drag"));
      };
      area.onpointerup=e=>{
        if(!origin||!e.isPrimary)return;
        const rect=selection(origin,point(e));origin=null;
        if(Math.min(rect[2],rect[3])>=.01)assign(rect);else picture();
      };
      area.onpointercancel=()=>{origin=null;picture();};
    }
    stage.replaceChildren(area);
    tools.replaceChildren(note(plan.size+" · "+plan.angle),
      ...(ids().length?[btn(outlines?"Hide marks":"Show marks",{quiet:true,onclick:()=>{outlines=!outlines;picture();}})]:[]),
      ...[v&&list.some(r=>r.guide)?btn(guide?"Hide guide":"Blocking",{quiet:true,onclick:()=>{guide=!guide;picture();}}):null,
        list.some(r=>data.prior?.[r.id])?btn((prior?"Hide ":"Compare ")+plan.previous,{quiet:true,onclick:()=>{prior=!prior;picture();}}):null].filter(Boolean));
  }
  function draw(){
    picture();
    const nodes=[row(title("Spatial intelligence"),note(plan.guide))];
    if(!list.length)nodes.push(note("No cast or props in this opening. Check the shot links in the Board."));
    const names=box("sp-cast",list.map(r=>{
      const size=r.cm?r.cm+" cm":"Size unset";
      const purpose=[size,r.axis,r.side&&"screen "+r.side,r.holder&&"with "+subject(r.holder)?.name].filter(Boolean).join(" · ");
      return h("button",{type:"button","aria-pressed":String(chosen===r.id),onclick:()=>{chosen=r.id;picks=[];outlines=true;draw();}},
        h("i",{style:{background:color(r.id)}}),box("",title(r.name),note(purpose)),note(marks[r.id]?"Marked":""));
    }));
    nodes.push(names);
    const people=list.filter(r=>r.kind==="person"&&r.measurable).sort((a,b)=>b.cm-a.cm);
    if(people.length>1)nodes.push(note(people.slice(1).map(r=>r.name+" is "+pct(r.cm/people[0].cm)+" of "+people[0].name+"’s height at equal depth.").join(" ")));
    if(plan.contact.length)nodes.push(note("Opening contact · "+plan.contact.map(i=>subject(i).name).join(" and ")));
    if(plan.notes.length)nodes.push(box("vi-score",plan.notes.map(note)));
    if(v&&chosen){
      if(!plan.reverse)for(const r of list){
        const old=data.prior?.[r.id],next=marks[r.id];
        if(!old||!next)continue;
        const before=old[0]+old[2]/2,after=next[0]+next[2]/2;
        if((before<.4&&after>.6)||(before>.6&&after<.4))
          nodes.push(note(r.name+" changed screen sides since "+plan.previous+". Check for a crossing or reverse angle."));
      }
      nodes.push(row(btn("Find in frame",{onclick:find}),btn("Remove box",{quiet:true,disabled:!marks[chosen],onclick:()=>{
        delete marks[chosen];picks=[];update();draw();
      }})));
      if(picks.length){
        nodes.push(box("vi-results",picks.map((r,i)=>{
          const preview=()=>{
            const el=stage.querySelector(".sp-candidate");
            if(el){
              const [left,top,width,height]=r.box.map(pct);
              Object.assign(el.style,{left,top,width,height});el.firstChild.textContent=String(i+1);
            }
          };
          return h("button",{type:"button",onmouseenter:preview,onfocus:preview,onclick:()=>assign(r.box)},
            title(String(i+1)),({owl:"OWLv2",grounding:"Grounding DINO",reference:"Design search"})[r.source],
            note(picks.some(other=>agreement(r,other))?"Overlap":"Select"));
        })));
      }
      nodes.push(note("Include feet and prop handles. Exclude shadows. Overlap alone cannot prove contact."));
      nodes.push(h("select",{"aria-label":"Scale comparison",onchange:e=>{mode=e.target.value;update();draw();}},
        opt("observe","Placement and contact only",mode),opt("equal","Compare at equal depth",mode),
        plan.level?opt("floor","Perspective · level floor",mode):null));
      if(mode==="floor")nodes.push(row(note("Horizon"),h("input",{type:"range",min:0,max:95,value:Math.round(horizon*100),
        "aria-label":"Horizon position",oninput:e=>{
          horizon=Number(e.target.value)/100;e.target.nextSibling.textContent=pct(horizon);update();picture();
        },onchange:draw}),note(pct(horizon))),note("Align the line with the vanishing horizon. Use standing figures on one flat surface."));
      if(mode==="equal")nodes.push(note("Use only complete standing figures and props facing the camera at the same distance."));
      if(mode==="observe"&&plan.depth)nodes.push(note("Depth cues in the direction can change apparent sizes."));
      if(suggested)nodes.push(note("AI suggestions use screen order. Confirm each subject before saving."));
      nodes.push(row(btn("Check spacing",{main:true,disabled:!ids().length,onclick:()=>check("check")}),
        btn("Save measurements",{disabled:!ids().length||(!dirty&&!!saved),onclick:()=>check("save")})));
      if(result){
        nodes.splice(1,0,box("vi-score sp-result",title("Measured frame"),result.metrics.map(m=>box("sp-metric",
          row(title(subject(m.id).name),note(pct(m.observed)+" / "+pct(m.target))),
          note("Measured / expected relative to "+subject(m.reference).name),
          box("sp-bar",h("i",{style:{width:pct(Math.min(1,m.observed/Math.max(1,m.target,m.observed)))}}),
            h("b",{style:{left:pct(m.target/Math.max(1,m.target,m.observed))}})))),
          !result.metrics.length&&mode!=="observe"?note("No comparable pair. Mark a standing figure and a second subject with known dimensions."):null,
          result.findings.length?result.findings.map(f=>box("sp-issue",note(f.observation),repair?btn("Draft repair",{quiet:true,onclick:()=>repair(f)}):null)):
            note("No flags from the marked areas. Check grips and other fine details visually.")));
      }
      if(saved)nodes.push(btn("Clear saved measurements",{quiet:true,onclick:()=>check("clear")}));
      nodes.push(note("Scale differences over 12% are flagged for review. Saving updates the clip check only. It leaves blocking and approvals intact."));
    }else nodes.push(note(plan.opening));
    side.replaceChildren(...nodes);
    if(picks.length)side.scrollTop=Math.max(0,side.querySelector(".vi-results").offsetTop-side.offsetTop-45);
    else side.scrollTop=0;
  }
  load();
  return panel;
}
