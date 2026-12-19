import {h} from "./ui.js";

const axes=["script","anatomy","continuity","camera"];
const words={absent:"N/A",strong:"Strong",sound:"Good",weak:"Weak",unclear:"Unclear"};
export function verdict(entries,winner,manual=false){
  if(winner!=null)return "Take "+winner+(manual?" recommended":" selected");
  return entries.every(t=>!t.passed)?"No take cleared review":"Selection pending";
}
export function rankings(entries,winner,manual=false){
  const summary=verdict(entries,winner,manual);
  const title=manual?h("strong",{},summary):h("summary",{},summary+" · "+entries.length+" assessed");
  return h(manual?"div":"details",{cls:"ts-review"},title,entries.map(t=>
    h("details",{cls:"ts-take"},h("summary",{},
      h("span",{cls:"ts-header"},h("strong",{},"Take "+t.n),
        h("small",{},t.passed?"Checks passed":"Review required")),
      h("span",{cls:"ts-grades"},axes.map(key=>h("span",{"data-grade":t.grades[key]},
        h("small",{},key),words[t.grades[key]]||"—")))),
      h("p",{},t.observation),
      t.notes.map(note=>h("p",{cls:"af-warning"},note)),
      t.advice.map(note=>h("p",{},note)),
      t.coverage.map(c=>h("small",{},"View "+c.view+" · "+c.label+" located in "+c.located+" / "+c.samples+" samples")),
      h("small",{},[t.opening!=null?"Opening similarity "+t.opening.toFixed(2):"",
        t.cut_error?"Cut offsets total "+t.cut_error+" frames":""].filter(Boolean).join(" · ")))) ,
    h("small",{},"Local AI ratings are estimates. Unresolved checks block automatic selection. Script and physical continuity have priority over camera work."));
}
