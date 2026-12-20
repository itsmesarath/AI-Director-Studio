import { h, btn, field } from "./ui.js";
import { compareTakes } from "./compare.js";

const row = (...kids) => h("div", { cls:"dir-row" }, kids);
const meta = t => h("p", { cls:"t-meta" }, t);
const text = (value, limit, rows) => h("textarea", { maxlength:limit, rows }, value || "");
export const matchesTake = (take, stamp) => !!take && !!stamp && take.n === stamp.n &&
  take.file === stamp.file && (take.sha256 ?? null) === (stamp.sha ?? null);

function save(ctx, title, body, label, values) {
  const { S } = ctx, p = S.data.project, name = S.name;
  const message = h("p", { cls:"dir-warn", role:"alert" });
  const submit = btn(label, { main:true, onclick:async () => {
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      await ctx.post("/ads/api/retakes/change",{ name,rev:p.rev,created:p.created,...values() });
      dialog.remove();
      if (S.name !== name) return;
      S.directorTab = "Retakes";
      S.page = "director";
      ctx.renderWork();
      S.root.querySelector(".ads-work").scrollTop = 0;
    } catch (e) { message.textContent = e.message; submit.disabled = false; }
  }});
  const dialog = ctx.dialog(title,h("div",{cls:"dir-stack rt-form"},body,message),
    [btn("Cancel",{quiet:true,onclick:()=>dialog.remove()}),submit]);
}

export function planRetake(ctx, sh, source, issue = "", brief = "", existing = null) {
  const goal = text(issue,1600,4), words = text(brief,400,3);
  const take = existing?.original.n ?? sh.kept;
  save(ctx,sh.id + " · Plan retake",[
    meta("Original take " + take + " · " + source),
    field("What needs to change?",goal),field("Direction for the next take",words),
    meta("This saves a review note. It leaves the kept take and prompt unchanged.")
  ],existing ? "Save changes" : "Add to Retakes",()=>({
    action:existing ? "edit" : "create", shot:sh.id,take,source,issue:goal.value,brief:words.value,
    id:existing?.id,version:existing?.version
  }));
}

export function retakesView(ctx, shots, frame) {
  const { S } = ctx, p = S.data.project, name = S.name;
  const area = h("section",{cls:"dir-stack rt-area"},meta("Reading retake plans…"));
  const kept = shots.filter(sh => sh.kept != null);
  const newShot = h("select",{"aria-label":"Kept shot to revisit"},kept.map(sh =>
    h("option",{value:sh.id},sh.id + " · Take " + sh.kept)));
  const action = (r,kind) => ({action:kind,id:r.id,version:r.version});
  function card(r) {
    const sh = p.shots[r.shot], done = r.state === "resolved";
    const original = sh?.takes.find(t=>matchesTake(t,r.original));
    const takes = (sh?.takes || []).filter(t=>t.file && t.n !== r.original.n);
    const choice = takes.find(t=>matchesTake(t,r.candidate)) || takes.at(-1);
    const pick = h("select",{"aria-label":"Compare against " + r.shot},takes.map(t =>
      h("option",{value:t.n,selected:t===choice},"Take " + t.n + (t.n===sh.kept ? " · kept" : t.status==="rejected" ? " · rejected" : ""))));
    const selected = () => takes.find(t=>t.n===Number(pick.value));
    const resolve = t => {
      const outcome = text("",600,3);
      save(ctx,r.shot + " · Resolve with take " + t.n,[
        h("p",{},r.issue),field("What did you verify?",outcome),
        meta("This records your decision. Keeping a take in the cut is a separate action.")
      ],"Mark resolved",()=>({...action(r,"resolve"),take:t.n,outcome:outcome.value}));
    };
    const reuse = h("input",{type:"checkbox",checked:r.seed != null,disabled:r.seed == null});
    const quality = h("select",{"aria-label":"Retake quality"},[["","Studio default"],["ltx25","LTX-2.5 Preview"],["ltx25_hd","LTX-2.5 Final"],["preview","H3 Preview"],["final","H3 Final"]].map(([value,label])=>
      h("option",{value,selected:value===""},label)));
    const preview = original ? frame(ctx,{...sh,kept:original.n}) : null;
    const pv = original?.provenance;
    const sourceInfo = [pv?.engine, pv?.width && pv?.height ? pv.width+" × "+pv.height : "",pv?.frames ? pv.frames+" frames" : ""].filter(Boolean);
    return h("article",{cls:"rt-card","data-done":String(done)},
      h("div",{cls:"rt-source"},preview,meta("Original · Take " + r.original.n),
        meta([r.quality,r.seed != null ? "Seed " + r.seed : "No recorded seed"].filter(Boolean).join(" · "))),
      h("div",{cls:"dir-stack"},
        row(h("strong",{},r.shot),h("span",{cls:"rt-state"},done ? "Resolved" : "Open"),meta(r.source)),
        h("p", {cls:"rt-issue"},r.issue),r.brief ? meta(r.brief) : null,
        pv?.prompt || sourceInfo.length ? h("details", {cls:"rt-settings"},
          h("summary", {}, "Original settings and prompt"),meta(sourceInfo.join(" · ")),
          pv.prompt ? h("p", {cls:"dir-words"},pv.prompt) : null) : null,
        !original ? h("p",{cls:"dir-warn"},"Original take unavailable. Check the shot or restore it from the bin.") : null,
        r.outcome ? meta((done ? "Verified" : "Last decision") + " on take " + r.candidate.n + " · " + r.outcome) : null,
        done && !sh?.takes.some(t=>matchesTake(t,r.candidate)) ? meta("The verified take is no longer available.") : null,
        done ? row(btn("Reopen",{onclick:()=>save(ctx,"Reopen " + r.shot,meta(r.issue),"Reopen issue",()=>action(r,"reopen"))})) :
        sh ? [
          row(btn("Edit plan",{quiet:true,onclick:()=>planRetake(ctx,sh,r.source,r.issue,r.brief,r)}),
            r.brief ? btn("Edit shot with brief",{onclick:()=>ctx.creativeEdit(sh.id,r.brief,"")}) : null,
            btn("Open shot",{quiet:true,onclick:()=>ctx.goTo({kind:"clip",id:sh.id})})),
          row(h("strong", {}, "Run settings"),quality,h("label",{},reuse," Reuse seed"),btn("Prepare run",{main:true,disabled:!original,
            onclick:()=>ctx.prepareRetake(sh.id,{...r,quality:quality.value,seed:reuse.checked?r.seed:null})})),
          meta("Uses current shot inputs. Check the prompt and settings before starting.")
        ] : null,
        original && takes.length ? row(h("strong", {}, "Candidate"),pick,btn("Compare A/B",{onclick:()=>compareTakes(ctx,sh,original,selected())}),
          done ? null : btn("Resolve with selected take",{onclick:()=>resolve(selected())})) : null,
        !done && original ? btn("Resolve with original",{quiet:true,onclick:()=>resolve(original)}) : null));
  }
  async function load() {
    try {
      const d = await ctx.get("/ads/api/retakes/status?" + new URLSearchParams({name}));
      if (!area.isConnected || S.name !== name) return;
      if (p.rev !== d.rev) { area.replaceChildren(btn("Refresh project",{onclick:ctx.reload})); return; }
      const open = d.plans.filter(r=>r.state==="open"), done = d.plans.filter(r=>r.state==="resolved");
      area.replaceChildren(row(h("h2",{cls:"t-section"},"Retake manager"),meta(open.length+" open · "+done.length+" resolved")),
        kept.length ? row(newShot,btn("Plan retake",{main:true,icon:"plus",onclick:()=>planRetake(ctx,p.shots[newShot.value],"Manual review")})) : meta("Keep a take on the Board to start a retake plan."),
        ...(open.length ? open.map(card) : [meta("No open issues. Add a plan here or from a visual review or film check.")]),
        ...(done.length ? [h("details",{cls:"dir-result"},h("summary",{},"Resolved · "+done.length),done.map(card))] : []));
    } catch (e) { area.replaceChildren(meta(e.message),btn("Try again",{onclick:load})); }
  }
  setTimeout(load,0);
  return area;
}
