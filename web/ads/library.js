// AI Director Studio: the Library inspector. One picture's versions, approve and lock, your own upload, and the
// make panel with its run card. Building a run card never starts a run: only a click on its Make button does (one click, one run).
import {characterIdentity} from "./character_identity.js";
import { h, icon, btn, pill, field, STATE_WORD, promptEditor, promptToSend, stepper, compare } from "./ui.js";
import { prompterButton } from "./prompter.js";
import { openTurn, openWide, openSheet } from "./turn.js";
import { setButton } from "./filmset.js";
import { openMove } from "./move.js";
import { openViews } from "./views.js";
import { openCharsheet } from "./charsheet.js";
import { CHARSHEET_LABEL, canCharsheet } from "./charsheet_logic.js";
import { isOrbit, orbitNote } from "./views_logic.js";
import { deleteButton } from "./bin.js";
import { canMove } from "./move_logic.js";
import { seedToSend, seedsMade, seedWord } from "./seed_logic.js";
import { hintFor, BOX_HINT, countWords, wordsWord, chosenLine, groupNotes, SIZES, SIZE_WORD, frameBody, orderWarnings, namedNotGiven, placeWordsLine } from "./words_logic.js";

const SOURCE_WORD = { set: "Set Studio", studio: "Made here", upload: "Your own picture", import: "Brought in", take: "From a take" };
const RECIPE_WORD = { design: "Design", variant: "Variant", state: "State", relight: "Relight", angle: "Move the camera", face: "Face close-up", region: "Region fix", refs: "Location and characters", orbit: "Views of this place", charsheet: CHARSHEET_LABEL };
const ui = { item: null, ver: null, make: null };  // what is open in the inspector, kept while the project reloads

export function select(el, options, value, onchange, label) {
  return h("span", { cls: "ads-select" }, h("select", { "aria-label": label, onchange: (e) => onchange(e.target.value) },
    options.map(([v, t]) => h("option", { value: v, selected: v === value }, t))), icon("down", 14));
}

// ---- folders: an item can follow a base (Mira, and Mira in her festival dress)
export const baseOf = (p, id) => (p.library[id]?.base && p.library[p.library[id].base] ? p.library[id].base : id);
export const members = (d, id) => { const b = baseOf(d.project, id); return [b, ...((d.folders || {})[b] || [])]; };

// Put one item under another (a card dropped onto a card, or chosen from the list in the panel). Asks first.
export function joinFolder(ctx, id, onto) {
  const { S, post, reload, toast, dialog } = ctx, d = S.data, p = d.project;
  const it = p.library[id], base = p.library[baseOf(p, onto)];
  if (!it || !base || it.id === base.id) return;
  if (it.kind !== base.kind) { toast(`A folder holds one kind of thing: ${d.names[it.id]} and ${d.names[base.id]} are not the same kind.`, "bad"); return; }
  const mine = (d.folders || {})[it.id] || [];
  const dlg = dialog(`Put ${d.names[it.id]} under ${d.names[base.id]}?`, h("div", { style: { display: "grid", gap: "8px" } },
    h("p", { cls: "t-body" }, `${d.names[base.id]} becomes the base of a folder. ${d.names[it.id]} follows it: it takes the base's description plus what is different, and its next pictures are made from the base's approved picture.`),
    it.kind !== "place" && it.name !== base.name ? h("p", { cls: "t-body" }, `It will be called ${base.name}, so the script and the voice find it. Its own name comes back if you take it out again.`) : null,
    mine.length ? h("p", { cls: "t-body" }, `${mine.length === 1 ? "The version" : `The ${mine.length} versions`} that follow${mine.length === 1 ? "s" : ""} it now ${mine.length === 1 ? "comes" : "come"} along.`) : null,
    h("p", { cls: "t-meta" }, "Nothing is deleted. Pictures already made stay as they are.")),
  [btn("Cancel", { onclick: () => dlg.remove() }), btn("Put it in the folder", { main: true, onclick: async () => {
    try { await post("/ads/api/library/folder", { name: S.name, id: it.id, base: base.id }); dlg.remove(); S.folder = base.id; S.sel = { kind: "item", id: it.id }; await reload(); toast(`${base.name}: a folder of ${members(S.data, base.id).length}`); }
    catch (e) { dlg.remove(); toast(e.message, "bad"); }
  } })]);
}

// A new version of something: a label to tell it apart, and one line saying what is different.
export function addVersion(ctx, baseId) {
  const { S, post, reload, toast, dialog } = ctx, d = S.data, base = d.project.library[baseOf(d.project, baseId)];
  const label = h("input", { placeholder: base.kind === "place" ? "morning" : "festival dress", maxlength: 40, "aria-label": "Label" });
  const differs = h("textarea", { rows: 3, "aria-label": "What is different", placeholder: base.kind === "place" ? "early morning, low sun from the left, mist over the water" : "wearing a red festival dress with gold trim, hair loose" });
  const why = h("span", { cls: "ads-why grow" });
  const dlg = dialog(`A version of ${d.names[base.id]}`, h("div", { style: { display: "grid", gap: "16px" } },
    field("Label", label, "Two or three words that tell this version apart."),
    field("What is different", differs, `One sentence. Everything else comes from ${d.names[base.id]}: its description, and its approved picture when this version's picture is made.`)),
  [why, btn("Cancel", { quiet: true, onclick: () => dlg.remove() }), btn("Add the version", { main: true, onclick: async () => {
    try { const j = await post("/ads/api/library/follower", { name: S.name, base: base.id, label: label.value, differs: differs.value }); dlg.remove(); S.folder = base.id; S.sel = { kind: "item", id: j.item.id }; await reload(); toast(`${S.data.names[j.item.id]} added`); }
    catch (e) { why.textContent = e.message; why.style.color = "var(--warn)"; }
  } })]);
}

function editDiffers(ctx, it) {
  const { S, post, reload, toast, dialog } = ctx, d = S.data;
  const a = h("textarea", { rows: 3, "aria-label": "What is different" }, it.differs || "");
  const why = h("span", { cls: "ads-why grow" }, "Used in pictures and clips made from now on.");
  const dlg = dialog(`What is different about ${d.names[it.id]}`, field("What is different", a, `One sentence. It is added to ${d.names[it.base]}'s description.`),
    [why, btn("Cancel", { quiet: true, onclick: () => dlg.remove() }), btn("Save", { main: true, onclick: async () => {
      try { await post("/ads/api/library/text", { name: S.name, id: it.id, fields: { differs: a.value } }); dlg.remove(); await reload(); toast("Saved"); } catch (e) { why.textContent = e.message; why.style.color = "var(--warn)"; }
    } })]);
}

function folderSection(ctx, it) {
  const { S, post, reload, toast } = ctx, d = S.data, p = d.project;
  const sec = (title, ...kids) => h("section", { cls: "ads-sec" }, title ? h("p", { cls: "t-meta" }, title) : null, kids);
  const row = (...kids) => h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", flexWrap: "wrap", alignItems: "center" } }, kids);
  const open = (id) => { S.folder = baseOf(p, id); S.sel = { kind: "item", id }; ctx.render(); };
  const mine = (d.folders || {})[it.id] || [];
  if (it.base && p.library[it.base]) {
    return sec("Folder", h("p", { cls: "t-body" }, "Follows ", h("button", { type: "button", cls: "ads-link", onclick: () => open(it.base) }, d.names[it.base]), "."),
      h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "What is different"),
      h("p", { cls: "t-body" + (it.differs ? "" : " dim") }, it.differs || "Nothing said yet. Say what is different, so its picture and its wording differ from the base."),
      // a view made by Move the camera: a new draft of it is made from the place, with the same three words
      it.camera && it.camera.move ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "Made with Move the camera, from the place's own picture.") : null,
      // a view cut out of a Views of this place clip: a new draft of it comes from a new clip, pressed on the place
      isOrbit(it) ? h("p", { cls: "t-meta", "data-part": "orbit", style: { marginTop: "8px" } }, orbitNote(it, d.names[it.base])) : null,
      row(it.camera && it.camera.move ? btn("Move the camera", { title: "A new draft of this view, made from the place's approved picture", onclick: () => openMove(ctx, it, it.camera.move) }) : null,
        btn("Edit what is different", { disabled: it.locked, onclick: () => editDiffers(ctx, it) }),
        btn("Take out of the folder", { quiet: true, title: "It keeps the description in force as its own. Nothing is deleted.", onclick: async () => {
          try { await post("/ads/api/library/leave_folder", { name: S.name, id: it.id }); S.folder = null; await reload(); toast(`${S.data.names[it.id]} is on its own again`); } catch (e) { toast(e.message, "bad"); }
        } })));
  }
  const others = Object.values(p.library).filter((o) => o.kind === it.kind && o.id !== it.id && !o.base);
  let onto = others[0]?.id;
  return sec("Folder", mine.length
    ? [h("p", { cls: "t-body" }, `The base of a folder. ${mine.length} version${mine.length === 1 ? " follows" : "s follow"} it:`),
      h("ul", { cls: "ads-list", style: { marginTop: "8px" } }, mine.map((id) => h("li", {}, icon("right", 16), h("button", { type: "button", cls: "ads-link", onclick: () => open(id) }, d.names[id]))))]
    : h("p", { cls: "t-body dim" }, "On its own. A version of it (another costume, another state, another light) follows it: the same description plus what is different, made from this picture."),
    row(btn(`Add a version of ${it.name}`, { icon: "plus", onclick: () => addVersion(ctx, it.id) }),
      it.kind === "place" ? btn("Turn the camera", { title: it.approved ? "A new angle of this place: the camera stays where it stood and turns" : "This place needs an approved picture first: it is the front of the set",
        disabled: !it.approved, onclick: () => openTurn(ctx, it) }) : null,
      canMove(it) ? btn("Move the camera", { title: it.approved ? "A view of this place from another spot: lower, higher or closer. The whole picture is drawn again" : "This place needs an approved picture first",
        disabled: !it.approved, onclick: () => openMove(ctx, it) }) : null,
      it.kind === "place" ? btn("Make the wide view", { title: it.approved ? "This place with what lies to its left and right, in one picture: its side views are made together" : "This place needs an approved picture first: it is the middle of the wide view",
        disabled: !it.approved, onclick: () => openWide(ctx, it) }) : null,
      canMove(it) ? btn("Views of this place", { title: it.approved ? "Four views of this place from round it, cut out of one clip that goes half way round: one press, one clip" : "This place needs an approved picture first: it is the view the camera starts from",
        disabled: !it.approved, onclick: () => openViews(ctx, it) }) : null,
      (it.kind === "person" || it.kind === "object") && !it.base ? btn("Make the three-view sheet", { title: it.approved ? "The same one close, from the front and from behind, on one sheet, for clips made from reference pictures" : "This needs an approved picture first: the sheet is made from it",
        disabled: !it.approved, onclick: () => openSheet(ctx, it) }) : null,
      canCharsheet(it) ? btn(CHARSHEET_LABEL, { title: it.approved ? "One still picture in six panels from MiniMax H3's reference model: three whole views and three close-ups, a version of the same sheet" : "This needs an approved picture first: the sheet is made from it",
        disabled: !it.approved, onclick: () => openCharsheet(ctx, it) }) : null),
    others.length ? h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", alignItems: "end" } },
      h("div", { style: { flex: 1, minWidth: 0 } }, field("Or put this one under", select(null, others.map((o) => [o.id, d.names[o.id]]), onto, (v) => { onto = v; }, "Put this one under"))),
      btn("Put it there", { disabled: it.locked, onclick: () => joinFolder(ctx, it.id, onto) })) : null);
}

import {markButton} from "./director_mark.js";
export function itemInspector(ctx, it) {
  const { S, media, post, get, reload, toast, dialog } = ctx;
  const d = S.data, p = d.project, name = d.names[it.id], st = d.states.library[it.id].state;
  if (ui.item !== it.id) { ui.item = it.id; ui.ver = null; ui.make = null; }
  if (it.kind === "voice") return voiceInspector(ctx, it);
  const versions = it.versions.filter((v) => v.file).slice().sort((a, b) => b.n - a.n);
  const cur = versions.find((v) => v.n === ui.ver) || versions.find((v) => v.n === it.approved) || versions[0] || null;
  const sec = (title, ...kids) => h("section", { cls: "ads-sec" }, title ? h("p", { cls: "t-meta" }, title) : null, kids);
  const act = async (path, body, done) => { try { await post(path, { name: S.name, id: it.id, ...body }); await reload(); if (done) toast(done); } catch (e) { toast(e.message, "bad"); } };
  const fresh = S.fresh && S.fresh.item === it.id && cur && S.fresh.n === cur.n;

  const head = sec(null, h("p", { cls: "t-card" }, name), h("p", { cls: "t-meta t-mono", style: { margin: "2px 0 8px" } }, it.id),
    h("div", { style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" } }, pill(st),
      it.locked ? h("span", { cls: "ads-pill", "data-state": "approved", title: "The approved picture cannot change while it is locked" }, "Locked") : null),
    (d.states.library[it.id].reasons || []).length ? h("ul", { cls: "ads-list", style: { marginTop: "8px" } }, d.states.library[it.id].reasons.map((r) => h("li", {}, icon("alert", 16), h("span", {}, r[0].toUpperCase() + r.slice(1) + (it.turnaround ? "." : ". Make its picture again, so it matches."))))) : null);

  const picture = cur ? sec(cur.n === it.approved ? "Approved picture" : `Version ${cur.n}`,
    cur.parent && cur.parent.file ? compare(media(cur.parent.file, 960), media(cur.file, 960), name)
      : h("div", { cls: "ads-bigpic" }, h("img", { src: media(cur.file, 960), alt: name, cls: fresh ? "develop" : null, decoding: "async" })),
    stepper(versions, cur, (n) => { ui.ver = n; ctx.renderInspector(false); }),
    markButton(ctx,"library",it.id,cur,n=>{ui.ver=n;}),
    versions.length > 1 ? h("div", { cls: "ads-versions", role: "group", "aria-label": "Versions" }, versions.map((v) => h("button", { type: "button", cls: "ver", "aria-pressed": String(v.n === cur.n),
      "aria-label": `Version ${v.n}${v.n === it.approved ? ", approved" : ""}`, onclick: () => { ui.ver = v.n; ctx.renderInspector(false); } },
      h("img", { src: media(v.file, 96), alt: "", loading: "lazy" }), h("span", { cls: "t-meta t-mono" }, "v" + v.n), v.n === it.approved ? h("span", { cls: "tick" }, icon("check", 12)) : null))) : null,
    h("p", { cls: "t-meta", style: { marginTop: "8px" } }, [SOURCE_WORD[cur.source] || cur.source, cur.width ? `${cur.width} x ${cur.height}` : null,
      cur.provenance?.recipe === "refs" ? `Location and characters: ${Object.keys(cur.inputs?.items || {}).map((id) => d.names[id] || id).join(", ")}`
        : cur.provenance?.recipe ? `${RECIPE_WORD[cur.provenance.recipe] || cur.provenance.recipe}${cur.parent ? ` of ${d.names[cur.parent.item] || cur.parent.item} v${cur.parent.n}` : ""}` : null,
      cur.provenance?.from_take ? `${cur.provenance.from_take.shot} take ${cur.provenance.from_take.take} at ${Number(cur.provenance.from_take.seconds).toFixed(2)} s` : null,
      cur.provenance?.recipe === "orbit" ? `about ${cur.provenance.deg} degrees round to the ${cur.provenance.side}, frame ${cur.provenance.frame}` : null,
      cur.provenance?.seed != null ? `seed ${cur.provenance.seed}` : null].filter(Boolean).join(" · ")),
    (cur.checks || []).length ? h("ul", { cls: "ads-list", style: { marginTop: "8px" } }, cur.checks.map((c) => h("li", {}, icon(c.level === "warn" ? "alert" : "dot", 16), h("span", {}, c.text)))) : null,
    h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", flexWrap: "wrap", alignItems: "center" } },
      cur.n !== it.approved ? btn("Approve this picture", { main: true, icon: "check", disabled: it.locked, onclick: () => act("/ads/api/library/approve", { n: cur.n }, `${name}: version ${cur.n} approved`) }) : null,
      cur.n !== it.approved && it.locked ? h("span", { cls: "ads-why" }, "Unlock it to choose another picture.") : null,
      it.approved != null ? btn(it.locked ? "Unlock" : "Lock", { onclick: () => act("/ads/api/library/lock", { locked: !it.locked }, it.locked ? `${name} unlocked` : `${name} locked`) }) : null,
      // to the bin, after a dialog that says what goes: never this picture while the item is locked on it
      Object.assign(deleteButton("Delete this picture", () => ctx.openDelete("version", { id: it.id, n: cur.n }, () => { ui.ver = null; }),
        it.locked && cur.n === it.approved ? "Unlock it to delete the picture it is locked on" : `Move version ${cur.n} to the bin`), { disabled: !!it.locked && cur.n === it.approved })))
    : sec(null, h("p", { cls: "t-body dim" }, "No picture yet. Make one below, or add your own."));

  const desc = Object.entries(it.descriptions || {}).filter(([, v]) => v);
  const ownText = it.kind === "person" ? (it.descriptions?.FULL || it.description) : it.description;
  const about = it.base && p.library[it.base] && !ownText
    ? sec("Description", h("p", { cls: "t-body" + (d.texts?.[it.id] ? "" : " dim") }, d.texts?.[it.id] || `${d.names[it.base]} has no description yet.`),
      h("p", { cls: "t-meta", style: { marginTop: "8px" } }, `From ${d.names[it.base]}, plus what is different. Change ${d.names[it.base]}'s description and this one changes with it.`),
      h("div", { style: { marginTop: "12px" } }, btn("Write its own description", { quiet: true, disabled: it.locked, title: "Its own description is used in place of the base's", onclick: () => editText(ctx, it) })))
    : sec(it.base && p.library[it.base] ? "Description (its own)" : "Description", it.description ? h("p", { cls: "t-body" }, it.description) : null,
    desc.map(([k, v]) => h("p", { cls: "t-body", style: { marginTop: "8px" } }, h("span", { cls: "t-meta" }, k[0] + k.slice(1).toLowerCase() + ": "), v)),
    !it.description && !desc.length ? h("p", { cls: "t-body dim" }, "No description yet. A design is made from it.") : null,
    h("div", { style: { marginTop: "12px", display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" } }, btn("Edit the description", { disabled: it.locked, onclick: () => editText(ctx, it) }),
      it.base && p.library[it.base] && ownText ? btn("Use the base's description", { quiet: true, disabled: it.locked, onclick: async () => {
        try { await post("/ads/api/library/text", { name: S.name, id: it.id, fields: it.kind === "person" ? { description: "", descriptions: { ...(it.descriptions || {}), FULL: "" } } : { description: "" } }); await reload(); toast(`${name} follows ${d.names[it.base]}'s description`); }
        catch (e) { toast(e.message, "bad"); }
      } }) : null, it.locked ? h("span", { cls: "ads-why" }, "Locked") : null));

  const used = Object.values(p.shots).filter((s) => s.uses.some((u) => u.item === it.id)).map((s) => s.id);
  const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true, "aria-label": "Choose a picture file", onchange: async () => {
    const f = file.files[0]; if (!f) return;
    const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });
    ui.ver = null; await act("/ads/api/library/upload", { filename: f.name, data }, "Your picture was added as a draft");
  } });

  const set = setButton(ctx, it, null, cur);
  return [head, ...(set ? [sec(null, set)] : []), picture,
    ...(it.kind==="person"&&!it.turnaround?[sec(null, btn("Character Identity", {disabled:!it.approved,
      title:it.approved?"Create reference views with Ideogram 4.6":"Approve a portrait first",onclick:()=>characterIdentity(ctx,it.id)}))]:[]),
    makePanel(ctx, it), folderSection(ctx, it),
    sec(null, file, btn("Add your own picture", { icon: "bringin", onclick: () => file.click() })),
    about, sec("Used in", h("p", { cls: "t-body" }, used.length ? `${used.length} shot${used.length === 1 ? "" : "s"}: ${used.slice(0, 12).join(", ")}${used.length > 12 ? " and more" : ""}` : "No shot uses this yet.")),
    deleteSection(ctx, it)];
}

// The whole item, with every version in its folder, to the bin: the dialog says what goes and which shots it leaves.
function deleteSection(ctx, it) {
  const { S } = ctx;
  return h("section", { cls: "ads-sec" }, deleteButton("Delete…", () => ctx.openDelete("item", { id: it.id }, () => { if (S.sel?.id === it.id) S.sel = null; }), `Move ${S.data.names[it.id] || it.id} to the bin`));
}

// A voice card: words only. H3 makes the voice with the clip; the same speaker id and the same words in every clip keep it the same.
function voiceInspector(ctx, it) {
  const { S } = ctx, d = S.data, p = d.project, st = d.states.library[it.id].state;
  const c = (d.voices || []).find((v) => v.item === it.id);
  const sec = (title, ...kids) => h("section", { cls: "ads-sec" }, title ? h("p", { cls: "t-meta" }, title) : null, kids);
  const kept = c ? c.shots.filter((s) => p.shots[s].kept != null) : [];
  return [
    sec(null, h("p", { cls: "t-card" }, d.names[it.id]), h("p", { cls: "t-meta t-mono", style: { margin: "2px 0 8px" } }, it.id),
      h("span", { cls: "ads-pill", "data-state": st }, st === "approved" ? "Described" : "No description yet")),
    sec("Speaker", c ? h("div", { cls: "ads-kv" }, h("span", { cls: "t-meta" }, "Id in every clip"), h("span", { cls: "t-mono" }, c.id),
      h("span", { cls: "t-meta" }, "Speaks in"), h("span", {}, `${c.shots.length} shot${c.shots.length === 1 ? "" : "s"}${c.narrator ? ", as narration over the picture" : ""}`))
      : h("p", { cls: "t-body dim" }, "Nobody in the script speaks under this name. A card is used when its name is the speaker's name.")),
    sec("How the voice sounds", it.description ? h("p", { cls: "t-body" }, it.description) : h("p", { cls: "t-body dim" }, "No description yet. Without one, H3 chooses a voice afresh in each clip."),
      h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "These words go into every clip this voice speaks in, word for word. H3 makes the voice together with the clip, so the same words each time are what keep it the same."),
      h("div", { style: { marginTop: "12px" } }, btn("Edit the voice", { main: !it.description, onclick: () => editText(ctx, it) }))),
    c && c.shots.length ? sec("Hear it", kept.length ? h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } }, kept.slice(0, 12).map((s) => btn(s, { icon: "play", title: `Review the kept clip of ${s}`, onclick: () => ctx.review(s) })))
      : h("p", { cls: "t-body dim" }, "No clip with this voice is kept yet.")) : null,
    deleteSection(ctx, it)];
}

// The notes on an item's words (word_notes), one line each; empty when there are none.
const notesList = (notes) => h("ul", { cls: "ads-list" }, (notes || []).map((n) => h("li", {}, icon("alert", 16), h("span", {}, n.text))));

export function editText(ctx, it) {
  const { S, post, reload, toast, dialog } = ctx;
  const nm = h("input", { value: it.name, maxlength: 80, "aria-label": "Name", disabled: Boolean(it.base) && it.kind !== "place", title: it.base && it.kind !== "place" ? "It takes its name from the base of its folder" : null });
  const person = it.kind === "person", voice = it.kind === "voice", place = it.kind === "place";
  const count = h("span", { cls: "t-meta dimmer", "aria-live": "polite" });
  const counted = () => { count.textContent = wordsWord(countWords(a.value)); };
  const a = h("textarea", { rows: voice ? 5 : 9, "aria-label": person ? "Full description" : "Description", oninput: () => counted() }, person ? (it.descriptions?.FULL || "") : (it.description || ""));
  counted();
  const b = person ? h("textarea", { rows: 3, "aria-label": "Close-up description" }, it.descriptions?.CLOSE || "") : null;
  const short = person ? h("textarea", { rows: 2, "aria-label": "In one line" }, it.descriptions?.SHORT || "") : null;
  const view = place ? h("input", { value: it.view || "", maxlength: 300, "aria-label": "How the reference picture shows it", placeholder: "Wide view from the gate at standing height, the whole yard in frame" }) : null;
  const lightHere = place ? h("textarea", { rows: 3, "aria-label": "The light here" }, it.light_here || "") : null;
  // which words the place's pictures use: its own, or the film's shared words (project.own_words_first)
  const used = place ? h("p", { cls: "t-meta" }, placeWordsLine((S.data.own_words || []).includes(it.id), it.description, ((S.data.project.text || {}).places || {})[it.place])) : null;
  const notesBox = h("div", { style: { display: "grid", gap: "8px" } });
  const showNotes = () => {
    const notes = (ctx.S.data.word_notes || {})[it.id] || [];
    const chosen = chosenLine((ctx.S.data.project.library[it.id] || it).chosen);
    notesBox.replaceChildren(...[notes.length ? h("p", { cls: "t-meta" }, "To look at in these words") : null, notes.length ? notesList(notes) : null,
      chosen ? h("p", { cls: "t-meta" }, chosen) : null].filter(Boolean));
  };
  showNotes();
  const sheet = person && !it.base ? h("input", { value: it.sheet || "", maxlength: 200, "aria-label": "How the reference picture shows them", placeholder: "One figure, full body, neutral standing pose, facing the viewer" }) : null;
  const why = h("span", { cls: "ads-why grow" });
  // A sacred or revered figure: new pictures and stills of them say they are shown with dignity. The Studio goes by the
  // name (Hanuman, Anjana, ...) unless it is said here. A version in a folder takes its base's, so only the base asks.
  const byName = (S.data.sacred || []).includes(it.id);
  const was = it.sacred === true ? "yes" : it.sacred === false ? "no" : "";
  let sacred = was;
  const sacredBox = person && !it.base ? field("A sacred or revered figure", select(null, [["", it.sacred == null ? `Go by the name (${byName ? "yes" : "no"})` : "Go by the name"], ["yes", "Yes"], ["no", "No"]], was, (v) => { sacred = v; }, "A sacred or revered figure"),
    "A sacred figure's new pictures and stills say: shown with dignity, a level camera, the face lit and readable.") : null;
  const dlg = dialog("Edit " + it.name, h("div", { style: { display: "grid", gap: "16px" } }, field("Name", nm),
    h("div", { style: { display: "grid", gap: "4px" } }, field(person ? "In full shots" : voice ? "How the voice sounds" : "What it is", a, hintFor(it.kind)), voice ? null : count, used),
    person ? field("In one line", short, BOX_HINT.short) : null,
    person ? field("In close-ups", b, BOX_HINT.close) : null,
    view ? field("How the reference picture shows it", view, BOX_HINT.view) : null,
    lightHere ? field("The light here", lightHere, BOX_HINT.light) : null,
    sheet ? field("How the reference picture shows them", sheet, "Leave empty for a person standing. For an animal or a creature say what it is, such as: One firefly, its whole body filling the frame, seen from the side.") : null,
    sacredBox, voice ? null : notesBox),
  [why, btn("Cancel", { quiet: true, onclick: () => dlg.remove() }), btn("Save the description", { main: true, onclick: async () => {
    const fields = it.base && it.kind !== "place" ? {} : { name: nm.value };
    if (person) fields.descriptions = { ...(it.descriptions || {}), FULL: a.value, CLOSE: b.value, SHORT: short.value }; else fields.description = a.value;
    if (view) { fields.view = view.value; fields.light_here = lightHere.value; }
    if (sheet) fields.sheet = sheet.value;
    if (sacredBox && sacred !== was) fields.sacred = sacred === "" ? null : sacred === "yes";  // sent only when it was changed here
    try { await post("/ads/api/library/text", { name: S.name, id: it.id, fields }); }
    catch (e) { why.textContent = e.message; return; }
    await reload();
    // what is still to look at in the words, read again after the save; with nothing left, the dialog closes as before
    if (voice || !((ctx.S.data.word_notes || {})[it.id] || []).length) { dlg.remove(); toast("Description saved"); return; }
    showNotes(); why.textContent = "Saved. What is still to look at is listed above.";
  } })]);
}

// Library > Words to look at: every note on the Library's words, the film's look first, then the items in Library order.
// Each item opens its Edit dialog. Advice only: nothing here blocks a picture.
export function openWordNotes(ctx, order) {
  const { S, dialog } = ctx, d = S.data, p = d.project;
  const groups = groupNotes(d.word_notes, d.names, order);
  const body = h("div", { style: { display: "grid", gap: "16px" } },
    h("p", { cls: "t-body" }, "What to look at in each description before its picture is made. A picture can be made as it is; better words give better pictures."),
    groups.map((g) => {
      const o = g.id ? p.library[(g.notes.find((n) => n.where && p.library[n.where]) || {}).where || g.id] : null;
      return h("section", { style: { display: "grid", gap: "8px" } },
        o ? h("div", { style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" } }, h("p", { cls: "t-card", style: { flex: 1, minWidth: 0 } }, g.name),
          btn(`Edit ${g.name}`, { quiet: true, disabled: !!o.locked, title: o.locked ? "Locked: unlock it to change its words" : null, onclick: () => { dlg.remove(); editText(ctx, o); } }))
          : h("p", { cls: "t-card" }, g.name),
        notesList(g.notes), g.id ? null : h("p", { cls: "t-meta" }, "Change it in Story, Look and places."));
    }));
  const dlg = dialog("Words to look at", body, [btn("Close", { quiet: true, onclick: () => dlg.remove() })]);
  dlg.querySelector(".ads-dialog")?.classList.add("is-wide");
  return dlg;
}

function makePanel(ctx, it) {
  const { S, media, get, post, reload, toast } = ctx;
  const d = S.data;
  const m = ui.make;
  const sec = (...kids) => h("section", { cls: "ads-sec ads-make" }, kids);
  if (it.turnaround && it.base && d.project.library[it.base]) {  // a three-view sheet is made from its person's or thing's picture, by its own card
    const ok = !!d.project.library[it.base].approved;
    return sec(btn("Make the three-view sheet", { main: true, icon: "plus", disabled: !ok, onclick: () => openSheet(ctx, it),
      title: ok ? `A new draft of the sheet, made from ${d.names[it.base]}'s approved picture` : `${d.names[it.base]} needs an approved picture first: the sheet is made from it` }),
      btn(CHARSHEET_LABEL, { disabled: !ok, onclick: () => openCharsheet(ctx, it),
        title: ok ? `A new six-panel draft of the sheet, made by MiniMax H3's reference model from ${d.names[it.base]}'s approved picture` : `${d.names[it.base]} needs an approved picture first: the sheet is made from it` }));
  }
  if (!m) {
    return sec(btn(it.versions.some((v) => v.file) ? "Make another picture" : "Make this picture", { main: true, icon: "plus", onclick: async () => {
      try {
        const r = await get(`/ads/api/library/recipes?name=${encodeURIComponent(S.name)}&id=${encodeURIComponent(it.id)}`);
        const has = it.versions.some((v) => v.n === it.approved && v.file) || r.relatives.length;
        ui.make = { recipes: r.recipes, relatives: r.relatives, recipe: has ? (it.kind === "place" ? "relight" : it.base ? "state" : "variant") : "design", parent: "", change: it.base ? (it.differs || "") : "", new_design: false, refs: [], actions: {},
          engine: "", seed: "", card: null, error: "", prompt: null, keep_detail: true,
          frame: {}, placed: false, added: [] };  // a Location and characters picture: how it is framed, Blocking's tick (off unless ticked), who was added by name
        if (ui.lastRecipe && ui.make.recipes.some((x) => x.id === ui.lastRecipe)) ui.make.recipe = ui.lastRecipe;  // the recipe you used last, when this item can use it
        const newest = it.versions.slice().sort((x, y) => y.n - x.n)[0];
        if (newest?.provenance?.recipe === "refs" && ui.make.recipes.some((x) => x.id === "refs")) ui.make.recipe = "refs";  // a picture of a location and characters is made that way again
        if (!ui.make.recipes.some((x) => x.id === ui.make.recipe)) ui.make.recipe = ui.make.recipes[0].id;
        if (ui.make.recipe === "refs") seedRefs(ctx, it, ui.make);
        await preview(ctx, it);
      } catch (e) { toast(e.message, "bad"); }
    } }));
  }
  const again = () => preview(ctx, it);
  const r = m.recipes.find((x) => x.id === m.recipe);
  const parents = [it.id, ...m.relatives].filter((id, i, a) => a.indexOf(id) === i && (id !== it.id || it.versions.some((v) => v.n === it.approved && v.file)));
  // What is typed is taken as it is typed, so a redraw never brings back an older text. The run card is asked for again
  // when the box is left, if the words are not the ones it was made for.
  const settle = () => { if (planSig(m) !== m.asked) again(); };
  const change = h("input", { value: m.change, placeholder: m.recipe === "relight" ? "soft dawn, cool and low from the left" : m.recipe === "state" ? "soaked by rain, fur dark and flat" : "a small clay lamp on the ledge",
    "aria-label": "What changes", oninput: () => { m.change = change.value; }, onchange: settle, onblur: settle });
  const shows = h("textarea", { rows: 3, "aria-label": "The frame as a whole", placeholder: "A wide shot through the trees, mist between the trunks",
    oninput: () => { m.change = shows.value; }, onchange: settle, onblur: settle }, m.change);
  const c = m.card, pl = c?.plan, e = c?.engine;
  // a picture starts with the button alone: one click, one run
  const ready = () => !!c && !c.blocked && !m.error;
  const reason = () => m.error || (c && c.blocked) || "One click starts one run. Nothing is retried.";
  const why = h("p", { cls: "ads-why", style: { marginTop: "8px" } }, reason());
  const base = c && c.accepted && !c.accepted.stale ? c.accepted.text : pl?.prompt;  // the prompt accepted in the Prompter for this recipe, else the built one
  const prompter = c && pl ? prompterButton(ctx, { kind: "picture", id: it.id, recipe: pl.recipe, title: `${d.names[it.id]} · ${RECIPE_WORD[pl.recipe] || pl.recipe}`,
    load: async () => ({ built: pl.prompt, current: m.prompt }), refresh: () => { m.prompt = null; preview(ctx, it); } }) : null;
  const go = btn("Make this picture", { main: true, disabled: !ready(), onclick: async () => {
    go.disabled = true;
    try {
      // no seed is sent unless one was typed: the Studio's server then picks a new one, so this picture is not the one before
      await post("/ads/api/library/run", { name: S.name, id: it.id, recipe: m.recipe, parent: m.parent || null, change: m.change, new_design: m.new_design, refs: m.refs, actions: actionsOf(m), engine: e.id, seed: seedToSend(m.seed), confirm: c.confirm, prompt: promptToSend(m, base), keep_detail: m.keep_detail, ...refsExtras(m, pl) });
      ui.lastRecipe = m.recipe; ui.make = null; ctx.renderInspector(false); toast(`Making a picture of ${d.names[it.id]}`); ctx.watchRuns();
    } catch (err) { m.error = err.message; ctx.renderInspector(false); }
  } });
  // When the engine's host answers the check, only what the answer changes is painted: the Checked row, the reason and
  // the button. The panel is not drawn again, so the field you are in stays as it is.
  const checkedWord = () => (m.check ? (m.check.valid ? (m.check.checked ? "ComfyUI accepts this run" : "Not checked (no engine host)") : "Not accepted") : "Checking");
  const checkedEl = h("span", {}, checkedWord());
  const errEl = h("p", { cls: "t-body", hidden: !m.error, style: { marginTop: "12px", color: "var(--warn)" } }, m.error || "");
  const warnEl = h("div", {});  // what the check says about the wording as it would go out (a picture the typed prompt leaves out)
  const warnings = () => warnEl.replaceChildren(...((m.check && m.check.warnings) || []).map((w) => h("p", { cls: "t-meta", style: { marginTop: "8px", color: "var(--warn)" } }, w)));
  warnings();
  m.paint = () => { checkedEl.textContent = checkedWord(); errEl.textContent = m.error || ""; errEl.hidden = !m.error; warnings(); why.textContent = reason(); go.disabled = !ready(); };
  const made = seedsMade(it.versions);
  return sec(h("div", { style: { display: "flex", alignItems: "center", gap: "8px", marginBottom: "12px" } }, h("p", { cls: "t-card", style: { flex: 1 } }, "Make a picture"),
      btn("", { quiet: true, icon: "x", title: "Close the make panel", onclick: () => { ui.make = null; ctx.renderInspector(false); } })),
    h("div", { style: { display: "grid", gap: "12px" } },
      field("Recipe", select(null, m.recipes.map((x) => [x.id, x.label]), m.recipe, (v) => { m.recipe = v; if (v === "refs") seedRefs(ctx, it, m); again(); }, "Recipe")),
      r?.needs_parent && parents.length > 1 ? field("Made from", select(null, parents.map((id) => [id, d.names[id] || id]), m.parent || parents[0], (v) => { m.parent = v; again(); }, "Made from")) : null,
      ["variant", "state", "relight"].includes(m.recipe) ? field(m.recipe === "relight" ? "The new light" : "What changes", change) : null,
      m.recipe === "refs" ? refPicker(ctx, it, m, again, settle) : null,
      m.recipe === "refs" ? field("The frame as a whole (optional)", shows, "The framing, and anything else in view. What each character does goes in their own box above.") : null,
      m.recipe === "refs" ? framePicker(m, again, settle) : null,
      m.recipe === "relight" ? h("label", { cls: "ads-tick" }, h("input", { type: "checkbox", checked: m.keep_detail, "aria-label": "Keep the fine detail of the original", onchange: (ev) => { m.keep_detail = ev.target.checked; again(); } }),
        h("span", { cls: "t-body" }, "Keep the fine detail of the original", h("span", { cls: "t-meta", style: { display: "block" } }, "Untick it when the new light takes weather away (rain, snow, fog): fine detail includes the rain."))) : null,
      m.recipe === "design" && m.relatives.length ? h("label", { cls: "ads-tick" }, h("input", { type: "checkbox", checked: m.new_design, "aria-label": "A new design", onchange: (ev) => { m.new_design = ev.target.checked; again(); } }),
        h("span", { cls: "t-body" }, "A new design, not a version of " + m.relatives.map((x) => d.names[x] || x).join(", "))) : null,
      c?.engines?.length > 1 ? field("Engine", select(null, c.engines.map((x) => [x.id, x.label + (x.usable ? "" : " (not ready)")]), e?.id || "", (v) => { m.engine = v; again(); }, "Engine")) : null),
    errEl,
    pl ? h("div", { cls: "ads-runcard" },
      h("p", { cls: "t-meta" }, "Run card"),
      pl.inputs.length ? h("div", { cls: "goesin" }, pl.inputs.map((i, n) => h("div", { cls: "ads-slot" }, h("span", { cls: "pic" }, h("img", { src: media(i.file, 96), alt: "", loading: "lazy" })),
        h("div", { style: { minWidth: 0 } }, h("p", { cls: "t-body ellipsis" }, `Picture ${n + 1}: ${c.names[i.item] || i.item} v${i.n}`), h("p", { cls: "t-meta" }, "Approved"))))) : h("p", { cls: "t-body dim" }, "Nothing goes in: a new design from the description."),
      h("div", { cls: "ads-kv", style: { marginTop: "8px" } },
        h("span", { cls: "t-meta" }, "Engine"), h("span", {}, e ? e.label : "None"),
        h("span", { cls: "t-meta" }, "Licence"), h("span", {}, e ? (e.licence || "not stated") : ""),
        h("span", { cls: "t-meta" }, "Made at"), h("span", { cls: "t-mono" }, `${pl.width} x ${pl.height}`),
        h("span", { cls: "t-meta" }, "Comes back"), h("span", {}, pl.finisher === "as_made" ? "As made" : pl.finisher === "resize" ? "As the engine made it, at the parent's size" : `At the parent's full size${pl.inputs[0]?.width ? ` (${pl.inputs[0].width} x ${pl.inputs[0].height})` : ""}`),
        h("span", { cls: "t-meta" }, "Checked"), checkedEl,
        h("span", { cls: "t-meta" }, "Time"), h("span", {}, c.minutes != null ? `about ${c.minutes < 1 ? Math.max(1, Math.round(c.minutes * 60)) + " s" : Math.round(c.minutes) + " min"}` : "not known yet (no run like it so far)"),
        // what is free on this computer now, as the server read it; under the card, its warning when less is free than the last picture of this size started with
        c.memory && c.memory.free ? [h("span", { cls: "t-meta" }, "Free now"), h("span", {}, c.memory.free)] : null),
      pl.recipe === "refs" && frameBody(m) && !pl.frame ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "The frame is not on this run card, so it is not sent with this run.") : null,
      pl.recipe === "refs" && m.placed && !pl.blocking ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "Nothing is placed on this run card: the pictures go in whole.") : null,
      (pl.placing || []).length ? [h("p", { cls: "t-meta", style: { marginTop: "8px" } }, "Where each one is placed"), pl.placing.map((t) => h("p", { cls: "t-meta", style: { marginTop: "4px" } }, t))] : null,
      orderWarnings(pl.warnings).map((w) => warnLine(ctx, m, w, again)),
      c.memory && c.memory.warn ? h("p", { cls: "t-meta", "data-memory": "low", style: { marginTop: "8px", color: "var(--warn)" } }, c.memory.warn) : null,
      warnEl,
      seedField(m, made, "picture"),
      promptEditor(m, base, base === pl.prompt ? c.last_edit : null, false, base !== pl.prompt),
      h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", flexWrap: "wrap" } }, go, prompter), why) : null);
}

// Location and characters: a picture made from approved Library pictures. One location (its layout and light are kept), then
// the characters, each with a box for what that character is doing in the picture, then things. Up to four pictures go in,
// as Picture 1, 2, 3: the location first, then the characters, then the things.
const REFS_MAX = 4;
const actionsOf = (m) => Object.fromEntries(Object.entries(m.actions || {}).filter(([id, t]) => (m.refs || []).includes(id) && String(t || "").trim()));

// What the panel starts with: what the last picture made this way used; else, for a version in a folder, its base as the character.
function seedRefs(ctx, it, m) {
  if ((m.refs || []).length) return;
  const p = ctx.S.data.project, ok = (id) => { const o = p.library[id]; return o && o.id !== it.id && (o.versions || []).some((v) => v.n === o.approved && v.file); };
  const last = (it.versions || []).slice().sort((a, b) => b.n - a.n).find((v) => v.provenance?.recipe === "refs");
  if (last) {
    m.refs = Object.keys(last.inputs?.items || {}).filter(ok);
    m.actions = { ...(last.provenance.actions || {}) };
    m.change = last.provenance.change || "";
    m.frame = { ...(last.provenance.frame || it.refs_plan?.frame || {}) };
  } else if (it.refs_plan) {  // planned with the AI: the location, the character and what the character is doing are already chosen
    m.refs = (it.refs_plan.refs || []).filter(ok);
    m.actions = { ...(it.refs_plan.actions || {}) };
    m.change = it.refs_plan.change || "";
    m.frame = { ...(it.refs_plan.frame || {}) };  // how the plan framed it: size, angle, where the camera stands, the light
  } else if (it.base && ok(it.base)) {
    m.refs = [it.base];
    m.actions = { [it.base]: it.differs || "" };
    m.change = "";
  }
}

function refPicker(ctx, it, m, again, settle) {
  const { S, media } = ctx, d = S.data, p = d.project;
  const approved = (o) => (o.versions || []).find((v) => v.n === o.approved && v.file);
  const can = Object.values(p.library).filter((o) => o.kind !== "voice" && o.id !== it.id && approved(o));
  if (!can.length) return h("p", { cls: "t-body dim" }, "No other picture in the Library is approved yet. Approve the location and the characters first; then they can go into this picture.");
  const full = m.refs.length >= REFS_MAX;
  const tile = (o, single) => {
    const on = m.refs.includes(o.id);
    return h("button", { type: "button", cls: "ads-ref", "aria-pressed": String(on), disabled: !on && full && !single, title: !on && full && !single ? `At most ${REFS_MAX} pictures go in` : null,
      "aria-label": `${d.names[o.id]}${on ? ", chosen" : ""}`,
      onclick: () => {
        if (on) m.refs = m.refs.filter((x) => x !== o.id);
        else if (single) m.refs = [...m.refs.filter((x) => p.library[x]?.kind !== o.kind), o.id];  // one location: choosing another takes its place
        else m.refs = [...m.refs, o.id];
        again();
      } },
      h("span", { cls: "pic" }, h("img", { src: media(approved(o).file, 96), alt: "", loading: "lazy" })), h("span", { cls: "t-body ellipsis" }, d.names[o.id]));
  };
  const box = (o, label, hint, placeholder) => {
    const lab = label.replace("{name}", o.name);
    const t = h("textarea", { rows: 2, "aria-label": `${lab} (${d.names[o.id]})`, placeholder, oninput: () => { m.actions = { ...m.actions, [o.id]: t.value }; }, onchange: settle, onblur: settle }, m.actions?.[o.id] || "");
    return field(lab, t, hint);
  };
  const group = (kind, title, empty, single) => {
    const list = can.filter((o) => o.kind === kind), chosen = list.filter((o) => m.refs.includes(o.id));
    if (!list.length) return h("div", {}, h("p", { cls: "t-meta" }, title), h("p", { cls: "t-body dim", style: { marginTop: "4px" } }, empty));
    return h("div", { style: { display: "grid", gap: "8px" } }, h("p", { cls: "t-meta" }, title),
      h("div", { cls: "ads-refs", style: { marginTop: 0 }, role: "group", "aria-label": title }, list.map((o) => tile(o, single))),
      kind === "person" ? chosen.map((o) => box(o, "What {name} is doing", `Where ${o.name} is in the frame, and the action. For example: in the middle distance, leaping from one thick branch to the next.`, "in the middle distance, leaping from one thick branch to the next"))
        : kind === "object" ? chosen.map((o) => box(o, "Where the {name} is (optional)", null, "on the water, near her feet")) : null);
  };
  return h("div", { style: { display: "grid", gap: "16px" } },
    group("place", "Location", "No location in the Library has an approved picture yet.", true),
    group("person", "Characters", "No character in the Library has an approved picture yet.", false),
    can.some((o) => o.kind === "object") ? group("object", "Things (optional)", "", false) : null,
    h("p", { cls: "t-meta" }, m.refs.length ? `${m.refs.length} of ${REFS_MAX} pictures chosen. The location keeps its layout and light; each character keeps face, proportions and costume.`
      : "Choose the location, then who is in the picture."));
}

// Who was added by the Add press beside a "named and not given" warning, while they are still among the pictures.
const addedOf = (m) => (m.added || []).filter((id) => (m.refs || []).includes(id));

// What a Location and characters run sends beyond the other recipes: only what its run card was built with, so the
// picture made is the one the card shows. The frame and Blocking's tick go when the card took them; who was added, always.
function refsExtras(m, pl) {
  if (m.recipe !== "refs") return {};
  const out = {};
  if (pl && pl.frame && frameBody(m)) out.frame = frameBody(m);
  if (pl && pl.blocking && m.placed) out.placed = true;
  if (addedOf(m).length) out.added = addedOf(m);
  return out;
}

// The frame: how close the camera is, where it stands and the light in this picture. An angle the plan gave is kept as it was.
function framePicker(m, again, settle) {
  m.frame = m.frame || {};
  const text = (k, label, placeholder) => {
    const t = h("input", { value: m.frame[k] || "", maxlength: 200, "aria-label": label, placeholder, oninput: () => { m.frame = { ...m.frame, [k]: t.value }; }, onchange: settle, onblur: settle });
    return field(label, t);
  };
  return h("div", { style: { display: "grid", gap: "12px" }, role: "group", "aria-label": "The frame" }, h("p", { cls: "t-meta" }, "The frame"),
    field("Size", select(null, [["", "Not said"], ...SIZES.map((s) => [s, `${SIZE_WORD[s]} (${s})`])], String(m.frame.size || "").toUpperCase(), (v) => { m.frame = { ...m.frame, size: v }; again(); }, "Size"),
      m.frame.angle ? `The plan's angle goes with it: ${m.frame.angle}.` : null),
    text("camera", "Where the camera stands", "inside the cave, looking out through its mouth"),
    text("light", "The light in this picture", "low sun from the left, on her face and shoulder"),
    h("label", { cls: "ads-tick" }, h("input", { type: "checkbox", checked: !!m.placed, "aria-label": "Place each one at its size (Blocking)", onchange: (ev) => { m.placed = ev.target.checked; again(); } }),
      h("span", { cls: "t-body" }, "Place each one at its size (Blocking)", h("span", { cls: "t-meta", style: { display: "block" } }, "Each character and thing goes in at its place and true size on the place's picture. Not for a close frame."))));
}

// One warning on a run card. Beside "the words name someone who is not one of the pictures", when that person has an
// approved picture: Add, which ticks them in. Nothing is sent until Make.
function warnLine(ctx, m, w, again) {
  const line = h("p", { cls: "t-meta", style: { marginTop: "8px", color: "var(--warn)" } }, w);
  const who = namedNotGiven([w], ctx.S.data.project.library, m.refs || [])[0];
  if (!who) return line;
  const full = (m.refs || []).length >= REFS_MAX;
  return h("div", { style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" } }, h("div", { style: { flex: 1, minWidth: 0 } }, line),
    btn(`Add ${who.name}`, { disabled: full, title: full ? `At most ${REFS_MAX} pictures go in: take one out first` : `Tick ${who.name} in. Nothing is made until you press Make.`,
      onclick: () => { m.refs = [...(m.refs || []), who.id]; m.added = [...(m.added || []), who.id]; again(); } }));
}

// The words and choices a run card is made for. When they differ from the card on the page, the card is asked for again.
const planSig = (m) => JSON.stringify([m.recipe, m.parent, m.change, m.new_design, m.engine, m.keep_detail, m.refs, actionsOf(m), m.direction, m.height, m.distance, frameBody(m), !!m.placed, addedOf(m)]);

// The seed on a run card: empty for a new one each time, or typed to make something again on purpose.
// `label`: the field's name, when one panel has two seeds (the still's and its layout's): each is named on its own.
export function seedField(m, made, what, label = "Seed") {
  const help = h("span", { cls: "t-meta dimmer" }, seedWord(m.seed, made, what));
  const box = h("input", { type: "text", inputmode: "numeric", autocomplete: "off", spellcheck: "false", maxlength: 16, value: m.seed || "", placeholder: "A new one", "aria-label": label,
    oninput: () => { m.seed = box.value; help.textContent = seedWord(m.seed, made, what); } });
  return h("label", { cls: "ads-field", style: { marginTop: "12px" } }, h("span", { cls: "t-meta" }, label), box, help);
}

async function preview(ctx, it) {
  const { S, get } = ctx, m = ui.make;
  const q = new URLSearchParams({ name: S.name, id: it.id, recipe: m.recipe, change: m.change, new_design: m.new_design ? "1" : "", engine: m.engine, parent: m.parent, keep_detail: m.keep_detail ? "1" : "0", refs: (m.refs || []).join(","), actions: JSON.stringify(actionsOf(m)) });
  if (m.recipe === "refs") {  // how the picture is framed, Blocking's tick and who was added by name: asked of the run card as they are sent with the run
    if (frameBody(m)) q.set("frame", JSON.stringify(frameBody(m)));
    if (m.placed) q.set("placed", "1");
    if (addedOf(m).length) q.set("added", addedOf(m).join(","));
  }
  m.asked = planSig(m);
  m.prompt = null;  // the recipe or its fields changed, so the built prompt did too
  m.check = null;
  try { m.card = await get("/ads/api/library/plan?" + q); m.error = ""; }
  catch (e) { m.card = null; m.error = e.message; }
  if (ui.make !== m) return;  // the panel was closed, or opened for something else, while the plan was read
  ctx.renderInspector(false);
  if (m.card && !m.card.blocked) {  // ask the engine's host whether it accepts this run; this only reads
    const asked = m.card;
    // the answer changes one row, the reason and the button: those are painted, the panel is not drawn again
    try { const c = await get("/ads/api/library/check?" + q); if (ui.make === m && m.card === asked) { m.check = c; if (!c.valid) m.error = "ComfyUI does not accept this run: " + c.error; m.paint?.(); } }
    catch (e) { if (ui.make === m && m.card === asked) { m.error = e.message; m.paint?.(); } }
  }
}

export function newItem(ctx) {
  const { S, post, reload, toast, dialog } = ctx;
  let kind = "place";
  const nm = h("input", { placeholder: "Cave at dawn", maxlength: 80, "aria-label": "Name" });
  const why = h("span", { cls: "ads-why grow" });
  const kinds = h("div", { cls: "ads-filters", role: "group", "aria-label": "Kind" }, [["place", "A place"], ["person", "A person"], ["object", "An object"]].map(([k, t]) =>
    h("button", { cls: "ads-chip", type: "button", "aria-pressed": String(k === kind), onclick: (e) => { kind = k; kinds.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === e.currentTarget))); } }, t)));
  const dlg = dialog("Add to the Library", h("div", { style: { display: "grid", gap: "16px" } }, kinds, field("Name", nm)),
    [why, btn("Cancel", { quiet: true, onclick: () => dlg.remove() }), btn("Add it", { main: true, onclick: async () => {
      try { const j = await post("/ads/api/library/add", { name: S.name, kind, item_name: nm.value }); dlg.remove(); S.sel = { kind: "item", id: j.item.id }; S.libKind = "all"; await reload(); toast(`${j.item.name} added`); }
      catch (e) { why.textContent = e.message; }
    } })]);
}

export const libraryState = ui;
export { STATE_WORD };
