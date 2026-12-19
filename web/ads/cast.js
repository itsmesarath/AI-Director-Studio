import { detailView } from "./detail.js";
import { h, btn } from "./ui.js";

const approved = item => item?.versions?.find(v => v.n === item.approved);
const note = text => h("p", { cls: "t-meta" }, text);

// Compare recorded versions, not faces. A still's inputs are stronger evidence
// than the list of items that happened to be approved when a clip was made.
export function castEvidence(sh, id, person, library = {}) {
  const take = sh.takes.find(t => t.n === sh.kept);
  const still = take ? sh.still.versions.find(v => v.sha256 && v.sha256 === take.inputs?.still) :
    approved(sh.still) || sh.still.versions.at(-1);
  // A three-view sheet can replace the portrait. Resolve the specific version used
  // by this take, then trace its design even when the approved sheet has changed.
  const refs = take?.inputs?.refs || {};
  const sheetId = Object.keys(refs).find(k => library[k]?.turnaround && library[k].base === id);
  const sheet = library[sheetId];
  const drawn = sheet?.versions.find(v => v.sha256 === refs[sheetId]);
  const sheetChanged = !!(sheet && approved(sheet)?.sha256 && approved(sheet).sha256 !== refs[sheetId]);
  const source = sheet ? drawn?.inputs?.items?.[id] : refs[id] || still?.inputs?.items?.[id];
  const version = source && person.versions.find(v => v.sha256 === source);
  const current = approved(person)?.sha256;
  const changed = !!(source && current && source !== current);
  const text = !source ? "No direct reference recorded" : !current ? "No current approval" :
    changed ? "Reference changed" + (version ? " · used v" + version.n : "") :
    "Matches approved reference v" + person.approved;
  const prefix = sheet ? (sheetChanged ? "Sheet changed" : "Sheet") + (drawn ? " v" + drawn.n : " unavailable") + " · " : "";
  return { take, still, source, sheetHash: refs[sheetId], changed: changed || sheetChanged, text: prefix + text, sheet: drawn };
}

export function castMarkKey(p, id, r) {
  return JSON.stringify(["ads.recheck", p.name, p.created, id, r.sh.id, r.take?.sha256 || r.still?.sha256, approved(p.library[id])?.sha256]);
}

export function visualMemory(ctx, id, person, ref, records) {
  const p = ctx.S.data.project, saved = person.visual_memory;
  const changed = saved && saved.sha256 !== ref?.sha256;
  const box = h("textarea",{rows:3,maxlength:400,"aria-label":person.kind==="person"?"Character appearance":"Reference details",
    placeholder:"Distinctive markings, silhouette, proportions, colors and accessories"});
  box.value = saved?.traits || "";
  const status = note("");
  const skip = new Set((saved?.exclude || []).filter(s=>p.shots[s]));
  const summary = h("summary",{});
  const count = () => { summary.textContent = "Apply to "+records.filter(r=>!skip.has(r.sh.id)).length+" of "+records.length+" shots"; };
  count();
  const shots = h("details",{},summary,h("div",{cls:"dir-row"},records.map(({sh}) =>
    h("label",{},h("input",{type:"checkbox",checked:!skip.has(sh.id),onchange:e=>{
      if(e.target.checked) skip.delete(sh.id); else skip.add(sh.id); count();
    }}),sh.id))));
  const panel = h("fieldset",{cls:"dir-stack cast-memory"});
  async function send(action) {
    const body = {name:p.name, id, created:p.created, rev:p.rev, sha256:ref?.sha256};
    panel.disabled = true;
    status.textContent = action==="suggest" ? "Reading the approved reference locally…" : "Saving…";
    try {
      if(action==="suggest") {
        const {traits} = await ctx.post("/ads/api/cast/suggest",body);
        const proposal = h("div",{cls:"dir-stack"},note(traits),btn("Use suggestion",{onclick:()=>{
          box.value=traits; proposal.remove(); status.textContent="Review and save to apply these notes.";
        }}));
        status.replaceChildren(proposal);
      } else {
        await ctx.post("/ads/api/cast/memory",{...body,clear:action==="clear",traits:box.value,exclude:[...skip]});
        if(ctx.S.name===p.name) await ctx.reload();
      }
    } catch(e) { status.textContent=e.message; }
    finally { panel.disabled=false; }
  }
  panel.append(h("legend",{},"Visual memory"),
    note(!ref ? "Approve a reference in Library to enable visual memory." :
      changed ? "Paused · These notes belong to reference v"+saved.version+". Review them before linking to v"+ref.n+"." :
      (saved?"Linked to reference v"+ref.n+" · ":"")+"Apply these features to future stills and clips. Existing footage stays unchanged."),
    box,shots,h("div",{cls:"dir-row"},
      btn(changed?"Link to current reference":"Save memory",{main:true,disabled:!ref,onclick:()=>send("save")}),
      btn(person.kind==="person"?"Suggest from portrait":"Suggest from reference",{disabled:!ref,onclick:()=>send("suggest")}),
      saved ? btn("Clear memory",{quiet:true,onclick:()=>send("clear")}) : null),status);
  return panel;
}

export function castView(ctx, shots, frame) {
  const { S } = ctx, p = S.data.project;
  const people = Object.keys(p.library).filter(id => p.library[id].kind === "person" && shots.some(s => s.uses.some(u => u.item === id)));
  if (!people.length) return note("Assign a person to a shot on the Board to review their appearances.");
  const name = id => S.data.names[id] || id;
  const id = people.includes(S.castId) ? S.castId : people[0];
  const select = h("select", { "aria-label": "Person to review", onchange: () => { S.castId = select.value; ctx.renderWork(); } },
    people.map(k => h("option", { value:k, selected:k === id }, name(k))));
  const person = p.library[id], ref = approved(person);
  const records = shots.filter(s => s.uses.some(u => u.item === id)).map(sh => ({ sh, ...castEvidence(sh, id, person, p.library) }));
  const flags = new Map();
  function markKey(r) {
    return castMarkKey(p, id, r);
  }
  for (const r of records) {
    try { if (localStorage.getItem(markKey(r)) === "1") flags.set(r, true); } catch {}
  }
  const tally = h("span", { cls: "t-mono", role: "status" });
  function count() { tally.textContent = records.length + " appearances · " + records.filter(r => r.changed).length + " changed references · " + flags.size + " marked"; }
  count();
  const reference = h("div", { cls: "dir-stack dir-reference" }, h("h2", { cls:"t-section" }, name(id)),
    ref?.file ? h("img", { loading:"lazy", src:ctx.media(ref.file,512), alt:name(id) }) : note("No approved picture yet."),
    note(ref ? "Approved · v" + ref.n : "Choose the reference in Library."),
    btn("Open Library", { onclick: () => { S.folder = null; ctx.goTo({ kind:"library", id }); } }));
  const grid = h("div", { cls:"dir-cast-grid" });
  const marked = h("input", { type:"checkbox", onchange: paint });
  const position = h("select", { "aria-label":"Frame position", onchange:paint },
    h("option", { value:"first" }, "Opening frames"), h("option", { value:"last" }, "Closing frames"));
  function paint() {
    count();
    const visible = records.filter(r => !marked.checked || flags.has(r) || r.changed);
    grid.replaceChildren();
    if (!visible.length) grid.append(note("No marked shots or changed references."));
    for (const r of visible) {
      const sh = r.sh;
      const previous = shots[shots.indexOf(sh)-1];
      const end = position.value === "last";
      const playable = t => /\.(mp4|mov|webm|m4v)$/i.test(t?.file || "");
      const available = r.take ? playable(r.take) : !!r.still?.file;
      const adjacent = previous && previous.scene === sh.scene && previous.kept != null && playable(r.take) &&
        playable(previous.takes.find(t => t.n === previous.kept)) &&
        previous.uses.some(u => u.item === id);
      const toggle = btn(flags.has(r) ? "Unmark" : "Mark for review", { disabled: !r.take && !r.still, onclick: () => {
        try {
          if (flags.has(r)) { localStorage.removeItem(markKey(r)); flags.delete(r); }
          else { localStorage.setItem(markKey(r), "1"); flags.set(r,true); }
          paint();
        } catch { ctx.toast("This browser could not save the mark.", "bad"); }
      } });
      const media = frame(ctx,sh,end);
      function compare(join) {
        const left = join ? { label:previous.id + " · Exit", media:frame(ctx,previous,true) } :
          { label:"Approved v" + ref.n, media:h("img", { src:ctx.media(ref.file,1024) }) };
        const right = { label:sh.id + (r.take ? (!join && end ? " · Exit" : " · Entrance") : " · Still"),
          media:frame(ctx,sh,!join && end,1024) };
        detailView(ctx, name(id) + " · Compare details", [left,right], flags.has(r) ? null : () => toggle.click());
      }
      const source = r.take ? "Take " + r.take.n : r.still ?
        (sh.still.approved === r.still.n ? "Still v" : "Draft still v") + r.still.n : "No picture";
      const used = (r.take || r.still)?.provenance?.visual_memory?.[id];
      const memory = person.visual_memory;
      grid.append(h("article", { cls:"dir-stack dir-result", "data-appearance":sh.id, "data-flag":String(r.changed || flags.has(r)) },
        h("strong", {}, sh.id + " · " + source), media, note(r.text),
        used ? h("details",{}, h("summary",{},used.sha256===ref?.sha256 && used.traits===memory?.traits && !memory?.exclude.includes(sh.id) ?
          "Memory used · v"+used.version : "Earlier memory · v"+used.version),note(used.traits)) :
          memory ? note(memory.exclude.includes(sh.id) ? "Excluded from memory" : "No memory recorded on this version") : null,
        r.changed ? note("Check the current portrait and sheet in Library before preparing a new preview.") : null,
        h("div", { cls:"dir-row" },
          available && ref?.file ? btn("Compare details", { quiet:true, onclick: () => compare(false) }) : null,
          adjacent ? btn("Compare with " + previous.id, { quiet:true, onclick: () => compare(true) }) : null),
        r.sheet?.file ? h("details", {}, h("summary", {}, "Reference sheet used"),
          h("img", { loading: "lazy", src: ctx.media(r.sheet.file, 512), alt: "Sheet used for " + sh.id, style: { width: "100%" } })) : null,
        h("div", { cls:"dir-row" }, toggle, btn("Open shot", { onclick: () => ctx.goTo({ kind:"clip", id:sh.id }) }),
          r.take && (flags.has(r) || r.changed) ? btn("Prepare retake", { onclick: () => ctx.prepareRetake(sh.id) }) : null)));
    }
  }
  paint();
  return h("section", { cls:"dir-stack dir-cast" },
    h("div", { cls:"dir-row" }, select, position, h("label", {}, marked, " Marked or changed"), tally),
    visualMemory(ctx,id,person,ref,records),
    note("The version check compares recorded picture files. Judge appearance in the frames. Marks stay in this browser for this reference and take."),
    h("div", { cls:"dir-cast-body" }, reference, grid));
}
