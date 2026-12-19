import { planRetake } from "./retakes.js";
import { h, btn, field } from "./ui.js";
import { costRows } from "./auto_logic.js";

const meta = t => h("p", { cls:"t-meta" }, t);
const row = (...kids) => h("div", { cls:"dir-row" }, kids);
const title = t => h("h2", { cls:"t-section" }, t);

export function creativeView(ctx) {
  const { S } = ctx, p = S.data.project, name = S.name;
  const area = h("section", { cls:"dir-stack" }, meta("Reading saved direction…"));
  const state = S.creative ||= { note:"", script:false, group:"" };
  const current = () => area.isConnected && S.name === name && S.creative === state;
  function critique(r, stale) {
    return h("div", { cls:"dir-stack" },
      meta(r.model + " · " + r.at.replace("T"," ") + (r.images ? " · Sampled footage" : r.script ? " · Screenplay included" : " · Shot plan")),
      r.images ? meta("Visual review · " + r.images.join(" / ")) : null,
      r.note ? meta("Your direction · " + r.note) : null,
      stale ? h("p", { cls:"dir-warn" }, "Earlier project revision. Check the current shot before reusing these ideas.") : null,
      h("p", {}, r.strategy),
      r.shots.map(s => {
        const sh = p.shots[s.id];
        const usable = !stale || (!r.images && r.unchanged?.includes(s.id));
        const edit = opening => {
          if (S.data.project.rev !== p.rev) return ctx.toast("Refresh to see the current shot.", "bad");
          ctx.creativeEdit(s.id, s.brief, opening ? s.opening : "");
        };
        return h("article", { cls:"dir-result" },
          row(h("strong", {}, s.id + " · " + s.purpose),
            sh ? btn("Open shot", { quiet:true, onclick: () => ctx.goTo({kind:"clip",id:s.id}) }) : null),
          s.correction ? h("p", {}, h("strong", {}, "Recommended correction · "),s.correction) : null,
          s.appearance ? h("p", {}, h("strong", {}, "Character details · "),s.appearance) : null,
          [["Composition",s.composition],["Camera",s.camera],["Continuity",s.continuity],
            ["Direction for the prompt",s.brief],["Proposed opening",s.opening]].map(([label,text]) =>
            h("p", {}, h("strong", {}, label + " · "), text)),
          sh ? meta("Current opening · " + (sh.opens || "None written")) : null,
          sh && usable ? row(r.images ? btn("Plan retake",{main:true,onclick:()=>planRetake(ctx,sh,"Visual review",s.correction || s.continuity,s.brief)}) : null,
            btn("Edit with brief", { onclick: () => edit(false) }),
            btn("Try opening and brief", { onclick: () => edit(true) })) : meta("Shot changed or removed. Read these notes as history."));
      }),
      meta("The brief fills What I want in Edit the shot. Try opening also replaces the unsaved opening. Review the fields before saving. Direct the shot is a separate AI request."));
  }
  async function load() {
    try {
      const data = await ctx.get("/ads/api/creative/status?" + new URLSearchParams({ name }));
      if (!current()) return;
      if (data.rev !== p.rev) {
        area.replaceChildren(meta("This project changed."),btn("Refresh project",{onclick:ctx.reload}));
        return;
      }
      paint(data);
      if (data.busy) setTimeout(() => { if (current()) load(); },2500);
    } catch (e) {
      if (current()) area.replaceChildren(meta(e.message),btn("Read reviews again",{onclick:load}));
    }
  }
  function paint(data) {
    const ids = data.groups.flatMap(g => g.ids);
    const kept = ids.filter(id => p.shots[id].kept != null);
    const visual = !!state.visual && kept.length > 0;
    const groups = visual ? kept.map(id => ({ scene:p.shots[id].scene, ids:[id], single:true })) : data.groups.flatMap(g => [g,...(g.ids.length > 1 ? g.ids.map(id => ({...g,ids:[id],single:true})) : [])]);
    if (!groups.length) {
      area.replaceChildren(meta("Plan shots in Story before requesting a critique."),btn("Open Story",{onclick:()=>ctx.setTab("story")}));
      return;
    }
    const key = g => (g.single ? "shot-" : "group-") + g.ids[0];
    const group = groups.find(g => key(g) === state.group) || groups[0];
    const sid = group.ids[0], shot = p.shots[sid], prev = p.shots[ids[ids.indexOf(sid)-1]];
    const canJoin = prev?.kept != null && prev.scene === shot.scene;
    const roles = [...new Set(shot.uses.map(u=>u.item))].filter(id => p.library[id]?.kind === "person" && p.library[id].approved != null);
    const previous = h("input", { type:"checkbox", disabled:data.busy, checked:canJoin && state.previous,
      onchange: () => { state.previous = previous.checked; } });
    const ref = h("select", { "aria-label":"Character reference", disabled:data.busy, onchange: () => { state.reference = ref.value; } },
      h("option", { value:"" }, "No character reference"),
      roles.map(id => h("option", { value:id, selected:id === state.reference }, (S.data.names[id] || id) + " · approved v" + p.library[id].approved)));
    function resetMode(value, groupKey = "") {
      Object.assign(state,{visual:value,group:groupKey,previous:false,reference:""});
      paint(data);
    }
    const select = h("select", { "aria-label":"Shots to direct", disabled:data.busy, onchange: () => {
      resetMode(visual,select.value);
    } }, groups.map(g => h("option", { value:key(g), selected:g===group }, "Scene " + g.scene + " · " + g.ids.join(", "))));
    const note = h("textarea", { rows:2, maxlength:600, disabled:data.busy,
      placeholder:"Let the audience notice the empty chair before the character does.",
      oninput: () => { state.note = note.value; } },state.note);
    const script = h("input", { type:"checkbox", checked:state.script, disabled:data.busy || !p.script,
      onchange: () => { state.script = script.checked; } });
    const status = h("p", { cls:"t-meta", role:"status" }, data.busy ? "Writing direction. You can leave this tab." : "");
    const preview = btn("Preview AI request", { main:true, disabled:data.busy, onclick:async () => {
      const body = { name, rev:p.rev, start:group.ids[0], single:!!group.single, note:note.value, script:!visual && script.checked && !!p.script,
        ...(visual ? {visual:true, previous:canJoin && previous.checked, reference:ref.value} : {}) };
      preview.disabled = true;
      status.textContent = "Preparing the request locally…";
      try {
        const info = await ctx.post("/ads/api/creative/card",body);
        if (!current() || !preview.isConnected) return;
        status.textContent = "";
        if (visual && (!info.images?.length || info.labels?.length !== info.images.length)) throw new Error("No frames to confirm. Refresh the project.");
        const confirm = btn(visual && info.card ? "Send images · one paid request" : info.card ? "Send one paid request" : "Ask local AI", { main:true, onclick:async () => {
          if (confirm.disabled || !current()) return;
          confirm.disabled = true;
          dialog.remove();
          paint({...data,busy:true});
          let error = "";
          try { await ctx.post("/ads/api/creative/review",{...body,card:info.token}); }
          catch (e) { error = e.message; }
          if (current()) {
            await load();
            if (error) ctx.toast(error + (info.card ? " Check AI spending before requesting again." : ""), "bad");
          }
        } });
        const dialog = ctx.dialog("Creative Director · " + group.ids.join(", "),
          h("div", { cls:"dir-stack" },
            visual ? h("div", { cls:"dir-samples" },info.images.map((image,i) =>
              h("figure", {},h("img",{src:"data:image/jpeg;base64,"+image,alt:info.labels[i]}),h("figcaption",{},info.labels[i])))) : null,
            visual && info.card ? h("p", { cls:"dir-warn" }, "The provider receives these images. The estimate below covers text only. Image charges are additional and vary by model.") : null,
            info.card ? costRows(info.card).map(([a,b]) => h("p", {}, h("strong", {}, a + " · "),b)) :
              h("p", {}, "Local AI · " + info.model + " · Uses this computer’s GPU"),
            meta(info.card ? "The selected provider receives the text below and the required answer format." : "This request stays on your computer."),
            visual ? meta("Black padding around sampled frames preserves the original framing. These samples exclude audio and final colour matching.") : null,
            meta("The response is saved as project notes. No changes to shots or render jobs."),
            h("details", {}, h("summary", {}, "Read the exact instructions and project text"),
              h("pre", { style:{whiteSpace:"pre-wrap",overflowWrap:"anywhere"} }, info.instructions + "\n\n" + info.text))),
          [btn("Cancel",{quiet:true,onclick:()=>dialog.remove()}),confirm]);
        dialog.firstChild.classList.add("dir-wide");
      } catch (e) { if (current()) status.textContent = e.message; }
      finally { preview.disabled = false; }
    }});
    const matching = data.reviews.filter(r => !!r.images === visual && r.shots.map(s=>s.id).join() === group.ids.join());
    const latest = matching[0];
    area.replaceChildren(
      row(title("AI Creative Director"),
        btn("Written plan",{main:!visual,disabled:data.busy,onclick:()=>resetMode(false)}),
        btn("Visual AI Director",{main:visual,disabled:data.busy || !kept.length,onclick:()=>resetMode(true)})),
      ...(!kept.length ? [meta("Keep a clip to enable visual review.")] : []),
      visual ? meta("Review a kept take before colour matching. Preview sampled frames and the neighbouring shot plans first. Choose a vision-capable model in Settings. Audio and motion between frames are outside this review.") :
      meta("Review a written scene for dramatic purpose, composition, camera and continuity. Includes the selected shots and neighbouring shot plans. No pictures or video are sent."),
      h("div", { cls:"dir-stack dir-check dir-creative" }, row(select,
        visual ? [canJoin ? h("label", {},previous," Include exit of " + prev.id) : null, roles.length ? ref : null] :
        h("label", {},script," Include full saved screenplay")),
        field("Creative direction (optional)",note), row(preview,status)),
      latest ? critique(latest,latest.rev !== p.rev) : meta("No saved critique for this selection."),
      h("details", { cls:"dir-result" }, h("summary", {}, "Review history · " + data.reviews.length),
        data.reviews.map(r => h("details", { cls:"dir-result" },
          h("summary", {}, r.images ? "Visual · " : "Plan · ", r.at.replace("T"," ") + " · " + r.shots.map(s=>s.id).join(", ")),
          critique(r,r.rev !== p.rev)))));
  }
  setTimeout(() => { if (current()) load(); },0);
  return area;
}
