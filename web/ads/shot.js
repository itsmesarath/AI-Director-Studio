// AI Director Studio: a shot on the Board. Its still, then its clip: run cards, takes, keep and reject, and review mode.
// A run card only reads. A still and a clip each start with one click on their Make button: one click, one run.
// The prompt on a shot's run card is shown, read only (plan section 25, step 5b): its words are changed in Edit the shot.
import { h, icon, btn, pill, field, seconds, stepper, saidOnce, markSaid, laidOn as laidOnCopy } from "./ui.js";
import { withLight } from "./look_logic.js";
import { reviewCard, reviewReady } from "./auto_review.js";
import {predictionCard,needsDecision} from "./predictive.js";
import { openBlocking } from "./blocking.js";
import { setButton } from "./filmset.js";
import { previewUrl } from "./blocking_logic.js";
import { aiShown, lookLine, wordDiff } from "./prompter_logic.js";
import { usedLine, priceWords, OTHER_AI } from "./settings_logic.js";
import { asksToBlock, collageOffered, stillQuery, stillPictures, layoutOffered, layoutChoice, exclusive, drawWord, layoutLicence } from "./still_logic.js";
import { select, members, seedField } from "./library.js";
import { refreshPrompter } from "./prompter.js";
import { seedToSend, seedsMade } from "./seed_logic.js";
import { oneTake, nextMomentAt, shotFields, promptParts, cutWord, tidyFields, countLine, lengthOf, readState, labelLine, reopenBox, saveBand, opensNote, opensOnStill, refineLine, withWords, changedBoxes, passLine, putBack, pressError, NEW_WORDS, WORDS_GO, CAMERA_HOLDS, LOOK_HOLDS,
  cardWords, handStart, byHand, hereLine, handReplaces, changeWordsName, CHANGE_WORDS, CHANGE_WORDS_TITLE, CARD_SHOWN, HAND_HELP, HAND_DIRTY, HAND_GO, HAND_UNDO, HAND_UNDO_TITLE, HAND_BACK, handUndoneLine,
  keptTitle, keptState, keptUndone, keptAsided, KEPT_HEAD, KEPT_HELP, KEPT_INTO, KEPT_INTO_TITLE, KEPT_ASIDE, KEPT_ASIDE_TITLE, KEPT_UNDO, KEPT_STILL, KEPT_INTO_DONE,
  draftState, draftText, DRAFTS_HEAD, DRAFTS_HELP, DRAFT_INTO, DRAFT_INTO_TITLE, DRAFT_ASIDE, DRAFT_ASIDE_TITLE, DRAFT_AGAIN, DRAFT_AGAIN_TITLE, DRAFT_INTO_DONE,
  DRAFT_ASIDE_BACK, DRAFTS_NOTE, DRAFTS_SHOW, draftsOpen, draftsWaiting } from "./editshot_logic.js";
import { lineRow, parseLines, angleOf, longestShot, saidWord, SIDE_CHOICES, continuityRows, continuityFields, FACING_HELP, VIEW_HELP, PATH_HELP, HANDS_HELP, handChoices } from "./page_logic.js";
import { whoIsIn } from "./film.js";
import { CAMERA_HELP, NOT_FOR, SAY_AGAIN, BAND_LINE, quietLine, quietWord, notForTitle, lengthWords } from "./craft_logic.js";
import { deleteButton } from "./bin.js";
import { whyBox } from "./why.js";
import { WHY_LABEL, WHY_NEVER, sceneLine, bandText } from "./why_logic.js";
import { openRain } from "./rain.js";
import { cutoutLines } from "./rain_logic.js";
import { clipFromChoices, PREV_HELP, OPEN_PREV_LABEL, OPEN_PREV_HELP, PREV_TOAST, CLIP_FROM_HELP, RATE_EXAMPLE, REF_FORMS, REF_FORM_HELP, startsFrom, engineWord, refRows, canClip as clipOpens, noStillWord, showsRefForm, OPENING_FORM_NOTE } from "./refclip_logic.js";
import { craftFolds } from "./review.js";
import { REASONS, reasonWord, stillOf, checkKey, stripLayout, LEVEL_ICON, warnings, askAgain, keepsCheck, canPin, pinFrame, takeFrames, pinWhat, pinChoices } from "./take_logic.js";
// A take drawn on a copy, in ui.laidOn's words, and a weather take named by its own light ("t4 blue hour", "Blue hour added to take 2.")
const laidOn = (t) => withLight(laidOnCopy(t), t);

// The prompt on a shot's run card (plan section 25, step 5b; decision 1): the words in force, read only, from the server's
// one answer to which words H3 reads (in_force, Phase 1), under the same line Edit the shot says (sourceLine). Nothing is
// typed here: Change the words opens Edit the shot. Make sends back typed wording only when it is the words in force
// (wording typed on an earlier run, still current), with the build the card was drawn from; the server takes nothing
// else typed, and refuses a start against a shot changed since (nothing is queued). `name` is the box's own name, so a
// redraw finds the right one again (a shot's inspector can hold the still's and the clip's at once).
function cardText(w, name) {
  return [h("p", { cls: "t-meta", style: { marginTop: "12px" } }, CARD_SHOWN),
    h("textarea", { cls: "ads-prompt-edit", rows: 9, readonly: true, spellcheck: "false", "aria-label": name, "data-part": "card-words" }, w.text),
    h("p", { cls: "t-meta", "data-part": "card-line", style: { marginTop: "4px" } }, w.line)];
}
// Change the words: in place of the Prompter's pen on a shot (step 5b). It opens Edit the shot on this clip's or still's
// words, at Direct the words.
const changeWords = (ctx, sh, kind, quiet) => btn(CHANGE_WORDS, { icon: "pen", quiet: !!quiet, title: CHANGE_WORDS_TITLE, label: changeWordsName(kind), onclick: () => editShot(ctx, sh, { tab: kind, at: "direct-words" }) });

const JOIN_WORD = { motion: "its motion", motion_sound: "its motion and sound" };

// openLayout {shot, n}: a layout to show when the shot is next drawn (Look on its arrival, or its run in the run list).
// The layouts are listed on the still's run card, so that card is opened on it.
const ui = { shot: null, still: null, take: null, makeStill: null, makeClip: null, openLayout: null };
export const shotState = ui;
const isVideo = (f) => /\.(mp4|webm|mov|mkv)$/i.test(f || "");

function player(ctx, take, big) {
  const src = ctx.media(take.file);
  return isVideo(take.file)
    ? h("video", { src, controls: true, loop: true, playsinline: true, preload: "metadata", cls: big ? "ads-player big" : "ads-player", "aria-label": `Take ${take.n}` })
    : h("img", { src, alt: `Take ${take.n}`, cls: big ? "ads-player big" : "ads-player" });
}
const fmtMin = (m) => (m == null ? "not known yet (no run like it so far)" : m < 1 ? `about ${Math.max(1, Math.round(m * 60))} s` : `about ${Math.round(m)} min`);
const sec = (title, ...kids) => h("section", { cls: "ads-sec" }, title ? h("p", { cls: "t-meta" }, title) : null, kids);
// What is free on this computer now, as the server read it for the run card, and its warning when less is free than the
// last finished run like this one started with. Advice: the Make button is the same either way.
const freeRow = (c) => (c.memory && c.memory.free ? ["Free now", c.memory.free] : null);
const freeWarn = (c) => (c.memory && c.memory.warn ? h("p", { cls: "t-meta", "data-memory": "low", style: { marginTop: "8px", color: "var(--warn)" } }, c.memory.warn) : null);
const kv = (...pairs) => h("div", { cls: "ads-kv", style: { marginTop: "8px" } }, pairs.filter(Boolean).map(([a, b, mono]) => [h("span", { cls: "t-meta" }, a), h("span", { cls: mono ? "t-mono" : null }, b)]));

function confirmBlock(m, word, label, start, note, beside) {
  // The Make button alone, for a picture and for a clip: one click, one run. The page sends the confirm word with the click,
  // and the server refuses a start without it, so nothing but this button starts a run.
  const off = () => m.error || m.card.blocked || (m.building?"Building 3D video…":m.card.reference_plan&&!m.guide?"Build the 3D reference first.":"") || (m.card.segments && !m.check?.valid ? "Checking the LTX workflow…" : "") || (needsDecision(m)?"Review the continuity conflict first.":"");
  const said = () => off() || note || "One click starts one run. Nothing is retried.";
  const go = btn(label, { main: true, disabled: !!off(), onclick: async () => { go.disabled = true; await start(word); } });
  go.style.flex = "1 0 auto";  // its words in full: Change the words beside it goes to the next line when both do not fit
  const why = h("p", { cls: "ads-why", style: { marginTop: "8px" } }, said());
  m.paintGo = () => { go.disabled = !!off(); why.textContent = said(); };
  return [h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", flexWrap: "wrap" } }, go, beside), why];
}
// The parts of a make panel that the engine host's answer changes: the line that says what is wrong, the Checked row,
// the button and its reason. When the answer comes they are painted in place; the inspector is not drawn again, so
// the prompt you are typing and where you had scrolled to stay as they are.
function liveParts(m, top) {
  const err = h("p", { cls: "t-body", hidden: !m.error, style: { color: "var(--warn)", marginTop: top || null } }, m.error || "");
  const seen = h("span", {}, checked(m));
  const warn = h("div", {});  // what the check says about the wording as it would go out (a picture the typed prompt leaves out)
  const warnings = () => warn.replaceChildren(...((m.check && m.check.warnings) || []).map((w) => h("p", { cls: "t-meta", style: { marginTop: "8px", color: "var(--warn)" } }, w)));
  warnings();
  m.paint = () => { err.textContent = m.error || ""; err.hidden = !m.error; seen.textContent = checked(m); warnings(); m.paintGo?.(); };
  return { err, seen, warn };
}

// No seed goes to the server unless one was typed in the run card: the Studio's server then picks a new seed for the
// take, so making a take again is not the same take again. (The check only asks whether the graph is accepted.)
const seedQuery = (q, m) => { const s = seedToSend(m.seed); if (s !== undefined) q.set("seed", String(s)); return q; };

// The shot's layouts (Draw the layout), newest first, each with `stale`: from the film as last read, else the layout card.
const layoutsOf = (ctx, sh, m) => ((ctx.S.data.layouts || {})[sh.id] || (m && m.layoutCard && m.layoutCard.layouts) || []);
// What a card read again keeps from the one before it.
// `since`: the words in force the card was drawn from, so wording typed for that build is never carried into a card
// drawn from another (a tick, a layout, Block this shot, Save the shot): it is set aside instead (reopenBox, F12).
const keepOf = (m) => ({ seed: m.seed, prompt: m.prompt, held: m.held, note: m.note, autoOff: m.autoOff, collage: m.collage, useLayout: m.useLayout, pick: m.pick, laySeed: m.lay.seed, since: (m.card && m.card.in_force) || null });

// keep: what stays when the card is read again (the collage tick, Paint from the layout and the layout picked; after a
// change of blocking, also the seed and the wording typed on the card). A first open keeps nothing: the ticks start off.
export async function openStill(ctx, sh, keep = {}) {
  const { S, get } = ctx, m = (ui.makeStill = { card: null, check: null, error: "", note: keep.note || "", held: keep.held ?? null, seed: keep.seed || "", engine: "", prompt: keep.prompt ?? null, collage: !!keep.collage, at: Date.now(),
    useLayout: !keep.collage && !!keep.useLayout, pick: keep.pick ?? null, layout: null, layoutCard: null, layoutError: "", lay: { seed: keep.laySeed || "", busy: false } });
  const blocking = (S.data.project.shots[sh.id] || {}).blocking || null;
  const offered = layoutOffered(blocking, S.data.project.library);
  if (m.useLayout) { const v = offered ? layoutChoice(layoutsOf(ctx, sh, m), m.pick) : null; m.layout = v ? v.n : null; if (!v) m.useLayout = false; }
  const q = stillQuery({ name: S.name, id: sh.id, engine: m.engine }, m.collage, m.layout);
  m.autoOff = !blocking && !!keep.autoOff;
  if (m.autoOff) q.set("collage", "0");
  // the layout's own card is read beside the still's: it only reads (a dry run), and a layout that cannot be drawn says why
  const lay = offered ? get("/ads/api/shot/layout_plan?" + new URLSearchParams({ name: S.name, id: sh.id })).then((c) => { m.layoutCard = c; }, (e) => { m.layoutError = e.message; }) : null;
  try { m.card = await get("/ads/api/shot/still_plan?" + q); } catch (e) { m.error = e.message; }
  if (lay) await lay;
  if (ui.makeStill !== m) return;
  dropOld(m, keep.since, keep.why || "ticks");
  ctx.renderInspector(false);
  if (m.card && !m.card.blocked) {
    try { const c = await get("/ads/api/shot/still_check?" + seedQuery(q, m)); if (ui.makeStill === m) { m.check = c; if (!c.valid) m.error = "ComfyUI does not accept this run: " + c.error; m.paint?.(); } }
    catch (e) { if (ui.makeStill === m) { m.error = e.message; m.paint?.(); } }
  }
}
// A card read again (`since`: the words in force the card before was drawn from; `why`: "saved", "ticks" or "shot"):
// wording typed for another build is set aside, not carried into this card (F12); see editshot_logic.reopenBox.
function dropOld(m, since, why) {
  const r = reopenBox(since, m.card && m.card.in_force, m.prompt, why);
  m.prompt = r.prompt;
  if (r.note) { m.held = r.held; m.note = r.note; }
}
import { stageClip } from "./clipqueue.js";

// Open a fresh preview card for a flagged shot. This never sends a run request.
export async function prepareRetake(ctx, id, plan = null) {
  const sh = ctx.S.data.project.shots[id];
  if (!sh) return;
  ui.makeClip = ui.makeStill = null;
  ctx.goTo({ kind: "clip", id });
  await openClip(ctx, sh, plan?.quality || null, null, plan);
  if (ctx.S.sel?.id === id && ctx.S.tab === "board" && !ctx.S.page)
    ctx.S.root?.querySelector(".ads-inspector .ads-make")?.scrollIntoView({ block: "start" });
}

export async function openGuidedClip(ctx,id,guide=null){
  ui.makeClip=ui.makeStill=null;
  ctx.goTo({kind:"clip",id});
  await openClip(ctx,ctx.S.data.project.shots[id],guide?.quality||null,null,null,null,guide?.count||1,guide?.reference_mode,guide?.sequence_key);
}
export async function openClip(ctx, sh, quality, why, plan = null, endVersion = null, count = 1, referenceMode, buildKey) {
  const was = quality ? ui.makeClip : null;  // the quality was changed on an open panel: the wording and the seed typed there stay
  const { S, get } = ctx, m = (ui.makeClip = { rev: S.data.project.rev, card: null, check: null, error: "", note: was ? was.note : "", held: was ? was.held : null, retake: plan || was?.retake, seed: was ? was.seed : String(plan?.seed ?? ""), quality: quality || "", prompt: was ? was.prompt : null });
  const q = new URLSearchParams({ name: S.name, id: sh.id, quality: m.quality });
  q.set("count",String(count));
  const mode=referenceMode ?? (was?.card?.segments && quality?.startsWith("ltx25") ? was.card.reference_mode : "");
  if(mode) q.set("reference_mode",mode);
  if(endVersion){m.endVersion=endVersion;q.set("end_version",String(endVersion));}
  if (!m.quality) q.delete("quality");
  try { m.card = await get("/ads/api/shot/clip_plan?" + seedQuery(q, m)); } catch (e) { m.error = e.message; }
  if (ui.makeClip !== m) return;
  if (m.card?.quality) {
    m.quality = m.card.quality;
    q.set("quality", m.quality);
  }
  if(m.card?.segments){
    q.set("sequence_key",m.card.sequence_key);
    m.ltxText = was?.card?.prompt?.text===m.card.prompt.text ? was.ltxText ?? m.card.prompt.text : m.card.prompt.text;
  }
  if (!m.card?.segments && !quality && !plan && m.card?.clip_from === "still" && !m.card.carry &&
      m.card.missing_models?.length && m.card.profiles?.pih3) {
    ctx.toast("Preview files are missing. Selected pi-H3 for this still.");
    return openClip(ctx, sh, "pih3", why);
  }
  dropOld(m, was && was.card ? was.card.in_force : null, why || "shot");
  if(m.card?.reference_plan && !m.card.blocked){
    m.buildReference=async()=>{
      if(m.building||ui.makeClip!==m)return;
      m.building=true;m.error="";m.check=null;
      ctx.renderInspector(false);
      try{
        const card=m.card;
        const result=await ctx.post("/ads/api/shot/reference_3d_run",{
          name:S.name,id:sh.id,quality:m.quality,count:card.segments.length,
          reference_mode:card.reference_mode,sequence_key:card.sequence_key,confirm:"BUILD_3D_REFERENCE"
        });
        if(ui.makeClip!==m)return;
        m.guide=result;
        q.set("reference_sha",result.reference_sha);
        m.check=await get("/ads/api/shot/clip_check?"+seedQuery(q,m));
        if(!m.check.valid)m.error="ComfyUI does not accept this run: "+m.check.error;
      }catch(e){m.error=e.message;}
      finally{m.building=false;if(ui.makeClip===m)ctx.renderInspector(false);}
    };
    if(buildKey===m.card.sequence_key)return m.buildReference();
    if(buildKey)m.error="The sequence changed. Review the current camera plan.";
    ctx.renderInspector(false);
    return;
  }
  ctx.renderInspector(false);
  if (m.card && !m.card.blocked) {
    try { const c = await get("/ads/api/shot/clip_check?" + seedQuery(q, m)); if (ui.makeClip === m) { m.check = c; if (!c.valid) m.error = "ComfyUI does not accept this run: " + c.error; m.paint?.(); } }
    catch (e) { if (ui.makeClip === m) { m.error = e.message; m.paint?.(); } }
  }
}
const checked = (m) => (m.check ? (m.check.valid ? (m.check.checked ? "Workflow ready" : "Not checked (no engine host)") : "Not accepted") : m.card?.blocked || m.error ? "Blocked" : m.building ? "Building 3D video…" : m.card?.reference_plan ? "Build reference first" : "Checking");

export function imageDirectionPanel(direction){
  if(!direction)return null;
  const section=(title,body)=>h("div",{},h("strong",{},title),h("p",{cls:"t-meta"},body));
  return h("details",{cls:"ads-image-direction"},
    h("summary",{},"Ideogram 4.6 · Camera & light"),
    section("Camera",direction.camera),section("Lighting",direction.lighting),
    h("ol",{},direction.roles.map(text=>h("li",{cls:"t-meta"},text))),
    h("details",{},h("summary",{},"Exact model caption"),
      h("textarea",{rows:8,readonly:true,"aria-label":"Ideogram instruction caption"},direction.caption)));
}

function stillPanel(ctx, sh) {
  const { S, media, post, toast } = ctx, m = ui.makeStill, d = S.data;
  if (!m) return null;
  const c = m.card, pl = c?.plan, e = c?.engine, w = pl ? cardWords(c.in_force, pl.prompt) : null;
  const live = liveParts(m);
  const blocking = (d.project.shots[sh.id] || {}).blocking || null;
  // The card's line asks for a blocking (compile.BLOCK_FIRST): this opens Blocking. Make stays as it is; nothing is kept
  // until the owner presses Propose the blocking or Save the changes there. Then the card is read again.
  const blockIt = pl && !blocking && asksToBlock(pl.warnings)
    ? btn("Block this shot", { icon: "grid", title: "Open Blocking for this shot: the place cut to this frame, and each one where the words put them", onclick: () => openBlocking(ctx, sh, { fromStill: true, changed: () => { const was = ui.makeStill; if (was) openStill(ctx, sh, keepOf(was)); } }) })
    : null;
  // A blocked still with a frame on the place: Picture 1 can be Blocking's collage itself (off unless ticked).
  const tick = pl && collageOffered(blocking) ? h("label", { cls: "ads-tick", style: { marginTop: "12px" } },
    h("input", { type: "checkbox", checked: !!m.collage, "aria-label": "Collage as Picture 1", onchange: (ev) => { const x = exclusive({ collage: m.collage, layout: m.useLayout }, "collage", ev.target.checked); openStill(ctx, sh, { ...keepOf(m), collage: x.collage, useLayout: x.layout }); } }),
    h("span", { cls: "t-body" }, "Collage as Picture 1",
      h("span", { cls: "t-meta", style: { display: "block" } }, "Picture 1 is the blocking's preview at full size, for where everyone is: the place cut to this frame with everyone in their boxes. Then each person's own picture, and a thing someone holds as its own picture. Unticked, the place's crop and each figure go in as their own pictures."))) : null;
  const shown = pl ? stillPictures(pl) : [];
  return h("div", { cls: "ads-make" }, h("div", { style: { display: "flex", alignItems: "center", gap: "8px", margin: "12px 0" } }, h("p", { cls: "t-card", style: { flex: 1 } }, "Make the still"),
      btn("", { quiet: true, icon: "x", title: "Close the still panel", onclick: () => { ui.makeStill = null; ctx.renderInspector(false); } })),
    live.err,
    predictionCard(ctx,m),
    pl ? h("div", { cls: "ads-runcard", style: { marginTop: 0 } }, h("p", { cls: "t-meta" }, "Run card"),
      shown.map((x, n) => x.layout
        ? h("div", { cls: "ads-slot" }, h("span", { cls: "pic" }, h("img", { src: media(x.layout.file, 96), alt: "", loading: "lazy" })),
          h("div", { style: { minWidth: 0 } }, h("p", { cls: "t-body ellipsis" }, `Picture ${n + 1}: ${x.label}`), h("p", { cls: "t-meta" }, "A draft layout: where everyone is, and how big")))
        : x.collage
        ? h("div", { cls: "ads-slot" }, h("span", { cls: "pic" }, h("img", { src: previewUrl(S.name, sh.id, null, m.at) + (pl.automatic ? "&automatic=1" : ""), alt: "", loading: "lazy" })),
          h("div", { style: { minWidth: 0 } }, h("p", { cls: "t-body ellipsis" }, `Picture ${n + 1}: the blocking's collage`), h("p", { cls: "t-meta" }, "Made from the approved pictures")))
        : h("div", { cls: "ads-slot" }, h("span", { cls: "pic" }, h("img", { src: x.input.detail ? "/ads/api/shot/detail_preview?" + new URLSearchParams({name:S.name,id:sh.id,index:n,t:m.at}) : media(x.input.file, 96), alt: "", loading: "lazy" })),
          h("div", { style: { minWidth: 0 } }, h("p", { cls: "t-body ellipsis" }, `Picture ${n + 1}: ${x.label || c.names[x.input.item] || x.input.item} v${x.input.n}`), h("p", { cls: "t-meta" }, "Approved")))),
      kv(["Engine", e ? e.label : "None"], ["Licence", e ? e.licence || "not stated" : ""], ["Made at", `${pl.width} x ${pl.height}`, true], ["Checked", live.seen], ["Time", fmtMin(c.minutes)], freeRow(c)),
      pl.standing_scale ? h("p", { cls: "t-meta ads-scale-note" }, pl.standing_scale) : null,
      pl.unreferenced?.length ? h("p",{cls:"t-meta ads-scale-note",style:{color:"var(--warn)"}},
        "No direct reference image for "+pl.unreferenced.join(", ")+". Check the opening frame and blocking before rendering.") : null,
      pl.warnings?.length ? h("details", { cls: "ads-shot-notes" },
        h("summary", {}, `Composition notes (${pl.warnings.length})`),
        pl.warnings.map(w => h("p", { cls: "t-meta", style: { marginTop: "8px" } }, w))) : null,
      blockIt ? h("div", { cls: "ads-prow", style: { marginTop: "8px" } }, blockIt) : null,
      pl.automatic || pl.insert || m.autoOff ? h("label", { cls: "ads-tick" },
        h("input", { type: "checkbox", checked: !!(pl.automatic || pl.insert), onchange: ev => openStill(ctx, sh, { ...keepOf(m), autoOff: !ev.target.checked }) }),
        h("span", { cls: "t-body" }, pl.detail_prompt ? "Automatic detail framing" : "Automatic blocking & collage",
          h("span", { cls: "t-meta", style: { display: "block" } }, pl.detail_prompt ? "Use cropped character references for the visible details. Turn off to use full portraits." : "Use the opening frame, cast heights and approved location to position the characters."))) : null,
      tick,
      layoutPart(ctx, sh, m, blocking),
      freeWarn(c),
      live.warn,
      seedField(m, seedsMade(sh.still.versions), "still"),
      imageDirectionPanel(pl.image_direction),
      w ? cardText(w, pl.image_direction?"Source wording for the caption":"The prompt for this still") : null,
      confirmBlock(m, c.confirm, "Make the still", async () => {
        try { await post("/ads/api/shot/still_run", { name: S.name, id: sh.id, engine: e.id, seed: seedToSend(m.seed), confirm: c.confirm, prediction_ack:m.predictionAck, ...w.send, ...(m.autoOff ? { collage: false } : m.collage ? { collage: true } : {}), ...(m.layout != null ? { layout: m.layout } : {}) }); ui.makeStill = null; ctx.renderInspector(false); toast(`Making the still for ${sh.id}`); ctx.watchRuns(); }
        catch (err) { m.error = err.message; ctx.renderInspector(false); }
      }, undefined, changeWords(ctx, sh, "still"))) : null);
}

// Draw the layout: a rough picture from the blocking's frame and boxes that puts each person in the place (Qwen Image 2.1
// with the Fun ControlNet), drawn with one press. The still can then be painted from it by H3-Image (Paint from the
// layout): the layout gives where everyone is and how big, each person's own picture gives the face and the costume.
// A layout is a draft that is never approved and never a first frame. The press sends the confirm word; nothing retries.
function layoutPart(ctx, sh, m, blocking) {
  const { S, media, post, toast } = ctx;
  if (!layoutOffered(blocking, S.data.project.library)) return null;
  const lc = m.layoutCard, pl = lc && lc.plan, e = lc && lc.engine, layouts = layoutsOf(ctx, sh, m), lay = m.lay;
  const fresh = layoutChoice(layouts, m.pick);
  const warn = (t) => h("p", { cls: "t-meta", style: { marginTop: "8px", color: "var(--warn)" } }, t);
  const off = () => lay.busy || !lc || !!lc.blocked || !pl;
  const go = btn(drawWord(layouts), { disabled: off(), onclick: async () => {
    if (off()) return;
    lay.busy = true; go.disabled = true;  // a second click while the first is on its way sends nothing
    try {
      await post("/ads/api/shot/layout_run", { name: S.name, id: sh.id, seed: seedToSend(lay.seed), confirm: lc.confirm });
      toast(`Drawing a layout for ${sh.id}`); ctx.watchRuns();
    } catch (err) { m.layoutError = err.message; }
    lay.busy = false;
    if (ui.makeStill === m) ctx.renderInspector(false);
  } });
  const pickOne = (v) => { m.pick = v.n; if (m.useLayout) openStill(ctx, sh, { ...keepOf(m), pick: v.n }); else ctx.renderInspector(false); };
  const tick = h("label", { cls: "ads-tick", style: { marginTop: "12px" } },
    h("input", { type: "checkbox", checked: !!m.useLayout, disabled: !fresh, "aria-label": "Paint from the layout", onchange: (ev) => {
      const x = exclusive({ collage: m.collage, layout: m.useLayout }, "layout", ev.target.checked);
      openStill(ctx, sh, { ...keepOf(m), collage: x.collage, useLayout: x.layout, pick: fresh ? fresh.n : null });
    } }),
    h("span", { cls: "t-body" }, "Paint from the layout",
      h("span", { cls: "t-meta", style: { display: "block" } }, fresh ? `Picture 1 is layout ${fresh.n}, for where everyone is and how big. Then each person's own picture, for the face and the costume.` : "Draw a layout first. One drawn before the blocking or a picture in it was changed cannot be used.")));
  return h("section", { cls: "ads-sec", "data-part": "layout", style: { marginTop: "12px" } }, h("p", { cls: "t-meta" }, "Layout"),
    !layouts.length ? h("p", { cls: "t-body" }, "Draw a quick layout first: a rough picture that puts each person in the place, from the blocking's boxes. MiniMax H3-Image then paints the still from it, with each person's own face and costume.") : null,
    m.layoutError ? h("p", { cls: "t-body", style: { marginTop: "8px", color: "var(--warn)" } }, m.layoutError) : null,
    pl ? kv(["Engine", e ? e.label : "None"], ["Licence", h("span", { style: { color: "var(--warn)" } }, layoutLicence(e))], ["Size", `${pl.width} x ${pl.height}`, true], ["Time", fmtMin(lc.minutes)],
      lc.gpu_note ? ["GPU", lc.gpu_note] : null, freeRow(lc)) : null,
    pl ? freeWarn(lc) : null,
    pl ? (lc.warnings || []).map(warn) : null,
    lc && lc.blocked ? warn(lc.blocked) : null,
    pl ? seedField(lay, seedsMade(layouts.map((v) => ({ n: v.n, seed: v.seed }))), "layout", "Seed for the layout") : null,
    h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", flexWrap: "wrap" } }, go),
    layouts.length ? h("div", { role: "radiogroup", "aria-label": "Layouts of this shot", style: { marginTop: "8px" } }, layouts.map((v) => h("div", { cls: "ads-slot", "data-layout": String(v.n) },
      h("span", { cls: "pic" }, v.file ? h("img", { src: media(v.file, 96), alt: `Layout ${v.n}`, loading: "lazy" }) : null),
      h("div", { style: { minWidth: 0 } },
        h("div", { style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" } }, h("span", { cls: "t-body" }, `Layout ${v.n}`), pill("draft"), v.seed != null ? h("span", { cls: "t-meta t-mono" }, `seed ${v.seed}`) : null),
        v.stale ? h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, v.stale) : null,
        h("label", { cls: "ads-tick", style: { marginTop: "4px" } },
          h("input", { type: "radio", name: `layout-${sh.id}`, checked: !v.stale && !!fresh && fresh.n === v.n, disabled: !!v.stale, "aria-label": `Paint from layout ${v.n}`, onchange: () => pickOne(v) }),
          h("span", { cls: "t-meta" }, "Paint from this one")))))) : null,
    tick);
}

// The film's frame-rate words for clips from reference pictures (settings.ref_rate): said in their summary only. The file
// stays at 24 frames a second, which the Cut and every join count in.
function ratePart(ctx, sh, c) {
  const { S, post, toast } = ctx;
  const words = h("input", { value: c.ref_rate || "", maxlength: 120, placeholder: RATE_EXAMPLE, "aria-label": "Frame-rate words for reference clips" });
  const save = btn("Save the words", { quiet: true, onclick: async () => {
    try { await post("/ads/api/project/ref_rate", { name: S.name, words: words.value }); toast(words.value.trim() ? "The frame-rate words are saved" : "The frame-rate words are taken away"); openClip(ctx, sh, ui.makeClip ? ui.makeClip.quality : null); }
    catch (e) { toast(e.message, "bad"); }
  } });
  const form = select(null, REF_FORMS, c.ref_form || "plain", async (v) => {
    try { await post("/ads/api/project/ref_form", { name: S.name, form: v }); toast(v === "plain" ? "Reference clips are written as plain paragraphs" : "Reference clips are written in MiniMax's sections"); openClip(ctx, sh, ui.makeClip ? ui.makeClip.quality : null); }
    catch (e) { toast(e.message, "bad"); }
  }, "Reference prompt form");
  return h("div", { style: { marginTop: "12px" } }, showsRefForm(c) ? field("Reference prompt form, for every reference clip", form, REF_FORM_HELP) : h("p", { cls: "t-meta" }, OPENING_FORM_NOTE),
    h("div", { style: { marginTop: "12px" } }, field("Frame-rate words, for every reference clip", words, `Optional. Added to the prompt of each clip made from reference pictures, for a drawn look: ${RATE_EXAMPLE}. The clip is made at 24 frames a second.`)),
    h("div", { cls: "ads-prow", style: { marginTop: "8px" } }, save));
}

function renderOnly(entry){
  const meta=entry?.provenance;
  return /Blender Stage|Sunlit Tidelands.*3D/.test(meta?.engine)||
    (meta?.engine==="Cinematic Render"&&meta?.settings?.transfer==="exact");
}
function motionControl(ctx,sh,c,m){
  const legacy=sh.takes.filter(t=>["Blender Stage","Sunlit Tidelands 3D"].includes(t.provenance?.engine)&&t.status!=="rejected");
  const guides=sh.motion_guides||[];
  if(!guides.length&&!legacy.length)return null;
  const g=guides.find(x=>x.n===sh.motion_id);
  const items=[["","Off · No motion guide"],...guides.map(x=>[String(x.n),x.engine+" · Guide "+x.n]),
    ...legacy.filter(t=>!guides.some(x=>x.sha256===t.sha256)).map(t=>["take"+t.n,"Extract movement from 3D take "+t.n])];
  const change=async value=>{
    const p=ctx.S.data.project;
    try{
      await ctx.post("/ads/api/director/tidelands_run",{name:p.name,created:p.created,rev:m.rev,id:sh.id,
        op:"select",legacy:value.startsWith("take"),guide:value?Number(value.replace("take","")):null});
      if(ctx.S.name!==p.name)return;
      await ctx.reload();
      if(ctx.S.name===p.name)await openClip(ctx,ctx.S.data.project.shots[sh.id],m.quality||null,null,null,m.endVersion,c?.segments?.length||1);
    }catch(e){ctx.toast(e.message,"bad");ctx.renderInspector(false);}
  };
  return h("div",{style:{marginTop:"12px"}},
    field("Motion guide",select(null,items,String(g?.n||""),change,"Video motion guide"),
      g?"The prompt includes these movement cues. Timing is approximate.":"Optional · use movement from a 3D preview."),
    g?h("p",{cls:"t-body"},c?.motion_guide?.cue||g.cue):null,
    g?h("details",{},h("summary",{},"View motion reference"),
      h("video",{controls:true,loop:true,preload:"none",src:ctx.media(g.file),style:{width:"100%",maxHeight:"240px"}})):null);
}

function ltxControls(ctx, sh, c, m){
  const choices=c.available.map((id,i)=>[String(i+1),i ? (i+1)+" shots · "+sh.id+" – "+id : "Single shot · "+id]);
  const scene=c.reference_plan;
  return h("div",{cls:"ads-ltx"},
    field("Shots in one generation",select(null,choices,String(c.segments.length),
      v=>openClip(ctx,sh,m.quality,null,null,null,Number(v)),"Shots in one generation"),
      "One continuous soundtrack. Camera cuts follow the prompt approximately."),
    field("Video guidance",select(null,[["","Text or opening image"],["cinematic","3D reference · Cinematic"],["close","3D reference · Close match"]],
      c.reference_mode||"",v=>openClip(ctx,sh,m.quality,null,null,null,c.segments.length,v),"Video guidance"),
      scene?"Cinematic gives LTX more room to restyle the scene. Close match follows the 3D shapes more closely.":"Use a 3D reference to rehearse camera and subject motion."),
    scene?h("div",{cls:"ads-runcard"},
      h("strong",{cls:"t-body"},scene.stage+" · "+scene.subject+" · "+scene.width+" × "+scene.height),
      scene.views.map(v=>h("p",{cls:"t-meta"},v.id+" · "+(v.start/24).toFixed(1)+"s · "+(v.continue_view?"continue · ":"")+v.view+" · "+v.move+" · "+v.motion)),
      m.guide?h("video",{src:ctx.media(m.guide.file),controls:true,preload:"metadata","aria-label":"3D reference preview",style:{width:"100%",maxHeight:"280px"}}):null,
      m.buildReference && (!m.guide||m.error)?btn(m.building?"Building 3D video…":m.error?"Retry 3D reference":"Build 3D reference",{
        disabled:!!m.building,onclick:m.buildReference}):null,
      h("p",{cls:"t-meta"},"Local 3D preview only. Review it before starting LTX. Change camera directions in Edit shot.")):null,
    c.segments.map((row,i)=>h("div",{cls:"ads-prow"},
      h("strong",{cls:"t-mono"},row.id),
      h("span",{cls:"t-body"},row.title),
      h("span",{cls:"t-meta"},(i ? row.continuing?"Continue":"Cut" : "Opening")+" · "+row.frames/24+"s"))),
    h("p",{cls:"t-meta"},"24 fps · "+c.prompt.displayed+" displayed frames · "+c.prompt.frames+" sampled"),
    c.clip_from==="text"?h("p",{cls:"t-meta"},"Text to video. Approve an opening still for image to video."):null);
}

function clipPanel(ctx, sh) {
  const { S, media, post, toast } = ctx, m = ui.makeClip;
  if (!m) return null;
  const c = m.card, cp = c?.prompt, prof = c?.profile, w = cp ? cardWords(c.in_force, cp.text) : null;
  const native=c?.segments, group=native?.length>1;
  const words=()=>native?{count:native.length,sequence_key:c.sequence_key,ltx_prompt:m.ltxText,
    ...(c.reference_plan?{reference_mode:c.reference_mode,reference_sha:m.guide?.reference_sha}:{})}:w.send;
  const live = liveParts(m, "12px");
  return h("div", { cls: "ads-make" }, h("div", { style: { display: "flex", alignItems: "center", gap: "8px", margin: "12px 0" } }, h("p", { cls: "t-card", style: { flex: 1 } }, "Make the clip"),
      btn("", { quiet: true, icon: "x", title: "Close the clip panel", onclick: () => { ui.makeClip = null; ctx.renderInspector(false); } })),
    c?.still?reviewCard(ctx,sh,sh.still.versions.find(v=>v.n===c.still.n),m):null,
    predictionCard(ctx,m),
    m.retake ? h("div", { cls:"rt-note" }, h("strong", {}, "Retake · Original " + m.retake.original.n),
      h("p", {},m.retake.issue), m.retake.brief ? h("p", { cls:"t-meta" },m.retake.brief) : null,
      h("p", { cls:"t-meta" }, "Check the current prompt and inputs. These notes are not added to the prompt.")) : null,
    c ? field("Video model and quality", select(null, Object.entries(c.profiles).map(([k, v]) => [k, v.label || k]), m.quality,
      v=>openClip(ctx,sh,v,null,null,null,v.startsWith("ltx25")&&native?native.length:1),"Video model and quality")) : null,
    native?ltxControls(ctx,sh,c,m):null,
    motionControl(ctx,sh,c,m),
    !native && c?.clip_from==="still" && !c.carry && c.still && sh.still.versions.length>1 ? field("Ending frame",select(null,
      [["","Free motion"],...sh.still.versions.filter(v=>v.n!==c.still.n&&v.status!=="rejected"&&!renderOnly(v)).map(v=>[String(v.n),"Still version "+v.n])],
      String(m.endVersion||""),v=>openClip(ctx,sh,m.quality,null,null,v?Number(v):null),"Ending frame")):null,
    m.endVersion?h("img",{src:media(sh.still.versions.find(v=>v.n===m.endVersion)?.file,192),alt:"Ending guide",style:{maxHeight:"120px"}}):null,
    live.err,
    c && c.blocked ? h("p", { cls: "t-body", style: { color: "var(--warn)", marginTop: "12px" } }, c.blocked) : null,
    cp && prof ? h("div", { cls: "ads-runcard" }, h("p", { cls: "t-meta" }, "Run card"),
      c.still && c.clip_from !== "still_refs" && c.clip_from !== "prev_refs" ? h("div", { cls: "ads-slot" }, h("span", { cls: "pic" }, h("img", { src: media(c.still.file, 96), alt: "", loading: "lazy" })),
        h("div", { style: { minWidth: 0 } }, h("p", { cls: "t-body" }, `First frame: the still, version ${c.still.n}`), h("p", { cls: "t-meta" }, "Approved"))) : null,
      refRows(c).map((r) => h("div", { cls: "ads-slot" }, h("span", { cls: "pic" }, r.file ? h("img", { src: media(r.file, 96), alt: "", loading: "lazy" }) : icon("image", 16)),
        h("div", { style: { minWidth: 0 } }, h("p", { cls: "t-body ellipsis" }, r.label), h("p", { cls: "t-meta" }, r.meta)))),
      native && c.open_prev ? h("p",{cls:"t-meta"},"Opening on "+c.open_prev.shot+" · take "+c.open_prev.take+" · frame "+c.open_prev.frame) : null,
      c.carry ? h("div", { cls: "ads-slot" }, h("span", { cls: "pic" }, icon(c.carry.sound ? "rights" : "right", 16)),
        h("div", { style: { minWidth: 0 } }, h("p", { cls: "t-body" }, `Starts on the last ${c.carry.frames} frames of ${c.carry.from}, take ${c.carry.take}`), h("p", { cls: "t-meta" }, c.carry.sound ? "With their sound · kept clip" : "Picture only · kept clip"))) : null,
      kv(["Engine", engineWord(c)], ["Made at", `${prof.width} x ${prof.height}, ${prof.steps} steps`, true], prof.hd ? ["Saved at", `${prof.hd.width} × ${prof.hd.height} · Real-ESRGAN`, true] : prof.upscale ? ["Enlarged to", `${prof.upscale.width} x ${prof.upscale.height}`, true] : null,
        prof.two_stage ? ["First steps at", `${prof.two_stage.width} x ${prof.two_stage.height}, ${prof.two_stage.first_steps} steps`, true] : null, ["Length", `${cp.seconds} s (${cp.displayed ?? cp.frames} frames)`, true],
        ["Voices", Object.entries(cp.speakers).map(([n, id]) => `${n} (${id})`).join(", ") || "Nobody speaks"], ["Checked", live.seen], ["Time", fmtMin(c.minutes)], freeRow(c)),
      (cp.said_in || []).length ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, saidWord(cp.said_in)) : null,
      c.opens_line ? h("p", { cls: "t-body", style: { marginTop: "8px" } }, c.opens_line) : null,
      c.opening_guidance ? h("p", { cls: "t-meta ads-scale-note" }, c.opening_guidance) : null,
      (c.notes || []).filter((w) => w !== c.blocked && w !== c.opens_line).map((w) => h("p", { cls: "t-meta", style: { marginTop: "8px", color: "var(--warn)" } }, w)),
      c.clip_from === "references" || c.clip_from === "still_refs" || c.clip_from === "prev_refs" ? ratePart(ctx, sh, c) : null,
      freeWarn(c),
      live.warn,
      seedField(m, seedsMade(sh.takes), "take"),
      ...(c.checks || []).map((x) => h("p", { cls: "t-meta", style: { marginTop: "8px", color: "var(--warn)" } }, x)),
      native ? field("LTX-2.5 prompt",h("textarea",{cls:"ads-prompt-edit",rows:10,maxlength:12000,
        "aria-label":"LTX-2.5 prompt",oninput:e=>{m.ltxText=e.target.value;}},m.ltxText),
        "Edit this run only or paste an Ask Director draft. Changing the shot range rebuilds the prompt.") :
        w ? cardText(w, "The prompt for this clip") : null,
      confirmBlock(m, c.confirm, group ? "Generate "+native.length+" shots together" : "Make the clip", async () => {
        if(ui.makeClip!==m || (native&&!m.check?.valid))return;
        if(!reviewReady(ctx,m))return;
        try { await post("/ads/api/shot/clip_run", { name: S.name, id: sh.id, quality: m.quality, end_version:m.endVersion, motion_id:c.motion_guide?.n??null, seed: seedToSend(m.seed), confirm: c.confirm, review_ack:m.reviewAck, prediction_ack:m.predictionAck, ...words() }); ui.makeClip = null; ctx.renderInspector(false); toast(group?"Making one LTX sequence for "+native.map(s=>s.id).join(", "):`Making the clip for ${sh.id}`); ctx.watchRuns(); }
        catch (err) { if(err.message.includes("Open the clip panel to review"))toast(err.message,"info");else m.error=err.message; ctx.renderInspector(false); }
      }, group ? "Starts one GPU job. Each shot receives a draft take for review." : "Make starts one clip now. Add to queue saves this choice for a later start.", native?null:changeWords(ctx, sh, "clip")),
      !group && !c.blocked && !c.carry && !c.open_prev && ["ltx25","ltx25_hd","preview", "final", "pih3_1080"].includes(m.quality) ?
        btn("Add to queue", { disabled: !!m.error || !!(c.reference_plan&&!m.check?.valid), title: "Stage this clip in Director → Render plan",
          onclick: () => {
            if(ui.makeClip!==m)return;
            if (m.error || !m.check?.valid) return toast(m.error || "Wait for the clip check to finish.", "bad");
            if(!reviewReady(ctx,m))return;
            if(needsDecision(m))return toast("Review the continuity conflict first.","info");
            stageClip(ctx, sh, c, { id: sh.id, quality: m.quality, seed: seedToSend(m.seed), confirm: c.confirm, review_ack:m.reviewAck, prediction_ack:m.predictionAck, ...words() }, native?m.ltxText:w.text, m.rev);
          } }) : null) : null);
}

// Change a shot by hand: its length, its camera cuts and the moments inside each, the spoken lines, the narration, the
// sound and music. Under the fields, "What H3 will read": the exact prompt, asked for as you type (nothing is saved until
// Save the shot), with each camera cut marked and the words that disagree said plainly. `opts.tab` ("clip" or "still"):
// the prompt shown first; `opts.at` "direct-words": opened from a card's Change the words, at Direct the words.
const LOOK_HELP = "What is seen standing still: depth, light, what is in the air, texture. Leave it empty and the prompt says nothing more about how it looks.";
const SIZES = [["EWS", "Extreme wide"], ["WS", "Wide"], ["MWS", "Medium wide"], ["MS", "Medium"], ["MCU", "Medium close-up"], ["CU", "Close-up"], ["ECU", "Extreme close-up"]];
export function editShot(ctx, sh, opts = {}) {
  const { S, post, reload, toast, dialog } = ctx;
  const sizeOf = (c) => { const s = String(c.size || String(c.framing || "").split(/[\s,-]/)[0] || "MS").toUpperCase(); return SIZES.some((x) => x[0] === s) ? s : "MS"; };
  let cuts = (sh.cuts || []).map((c) => ({ start: Number(c.start) || 0, size: sizeOf(c), angle: angleOf(c), camera: c.camera || "static", subject: c.subject || "", action: c.action || "",
    look: c.look || "", moments: (c.moments || []).map((m) => ({ at: Number(m.at), action: m.action || "" })) }));
  if (!cuts.length) cuts.push({ start: 0, size: "MS", angle: "", camera: "static", subject: "", action: sh.action || "", look: "", moments: [] });
  const order = S.data.project.scenes.flatMap((sc) => sc.shots), first = order[0] === sh.id;
  const length = h("input", { type: "number", min: 3, max: longestShot(sh.join, first), step: 0.5, value: sh.length_s, "aria-label": "Length of the shot in seconds" });
  const opens = h("input", { value: sh.opens || "", maxlength: 300, placeholder: "Mili stands at the door, one hand on the frame", "aria-label": "As the shot opens" });
  const opensHelp = h("span", {}, opensNote(null));  // said again once the preview says how the clip is made (a first-frame clip never reads it)
  // no maxlength: the browser cut a long paste silently (Temple pond S01, 23 Nov). The count says it; Save refuses over 400.
  const sound = h("input", { value: sh.sound || "", "aria-label": "Sound in this shot" });
  const music = h("input", { value: sh.music || "", placeholder: "a slow bamboo flute over a soft drone", "aria-label": "Music in this shot" });
  const soundCount = h("span", { "data-part": "sound-count" }), musicCount = h("span", { "data-part": "music-count" });
  const counts = () => [[sound, soundCount], [music, musicCount]].forEach(([box, out]) => { const c = countLine(box.value); out.textContent = c.text; out.style.color = c.over ? "var(--warn)" : ""; });
  counts();
  const lines = h("textarea", { rows: 2, "aria-label": "Spoken lines" }, (sh.lines || []).map(lineRow).join("\n"));  // a voice from off screen is written NAME (V.O.): words
  const narr = h("textarea", { rows: 2, "aria-label": "Narration" }, (sh.narration || []).join("\n"));
  // Why this shot (plan section 25, step 7b): the owner's reason, saved with the shot and given to Direct; never in a prompt.
  // The scene's own notes are said beside it, and changed in Story or on the Board (Scene notes).
  const purpose = whyBox("purpose", sh.purpose);
  const directions = Object.entries({landmark:"Spatial landmark",exit:"Visible exit state",check:"Visual check"})
    .map(([key,label]) => ({key,label,input:h("input",{value:sh.direction?.[key] || "",maxlength:240,"aria-label":label})}));
  const scn = S.data.project.scenes.find((x) => x.id === sh.scene);
  const whyPart = h("div", { cls: "ads-cutrow", "data-part": "why" },
    field(WHY_LABEL.purpose, purpose.input, purpose.help),
    h("details",{},h("summary",{},"Sequence direction"),
      directions.map(({label,input})=>field(label,input)),
      h("p",{cls:"t-meta"},"Direct uses these notes to plan the shot. Edit the action and timed moments below to change what the clip shows.")),
    scn && sceneLine(scn) ? h("p", { cls: "t-meta" }, `Scene ${scn.id}: ${sceneLine(scn)}`) : null,
    h("p", { cls: "t-meta dimmer" }, WHY_NEVER));
  const endOf = (i) => (i + 1 < cuts.length ? Number(cuts[i + 1].start) : Number(length.value) || Number(sh.length_s) || 5);
  let ask = () => {};
  // Direct the words' answer: the boxes it changed carry a tape "New words, not saved", with the words before, until Save
  // the shot, Put the earlier words back, or the next answer (plan section 25, step 5a)
  // `was`: the words before the first unsaved answer, kept until Save, Put the earlier words back or Cancel, so a second press
  // marks every box that still differs from them and Put back goes to them, not to the answer before (review of 5a)
  let fresh = { keys: [], was: null };
  const nowWords = () => ({ opens: opens.value, sound: sound.value, music: music.value, cuts });
  const alsoBefore = (fn) => { if (fresh.was) { fresh.was.cuts = fn(fresh.was.cuts); fresh.keys = changedBoxes(fresh.was, nowWords()); } };
  const newTape = (key, before) => (fresh.keys.includes(key) ? h("div", { cls: "ads-newwords", "data-part": "new-words", "data-box": key },
    h("span", { cls: "tape t-meta" }, NEW_WORDS), h("span", { cls: "t-meta" }, `Before: ${String(before || "").trim() || "(empty)"}`)) : null);
  const box = h("div", { style: { display: "grid", gap: "12px" } });
  const draw = () => box.replaceChildren(...[
    cuts.length > 1 ? h("div", { cls: "ads-cutrow", "data-part": "cuts-note" },
      h("p", { cls: "t-body", style: { color: "var(--warn)" } }, `This makes ${cuts.length} shots inside one clip: planned cuts at ${cuts.slice(1).map((c) => `${Number(c.start)} s`).join(", ")}.`),
      h("p", { cls: "t-meta" }, "If it is one continuous moment, make it one take: each later cut's words become a moment at its time, and its framing and camera go."),
      h("div", {}, btn("Make it one take", { onclick: () => { cuts = oneTake(cuts); alsoBefore((w) => oneTake(w)); draw(); paintTapes(); ask(); } }))) : null,
    ...cuts.map((c, i) => {
      const start = h("input", { type: "number", min: 0, max: 15, step: 0.5, value: c.start, disabled: i === 0, "aria-label": `Cut ${i + 1} starts at, seconds`, oninput: () => { c.start = Number(start.value); } });
      // no maxlength on Camera or How it looks: a paste is never cut short in silence (step 1, Sound and Music); the count says it and Save refuses over it
      const camCount = h("span", { "data-part": `camera-count-${i + 1}` }), lookCount = h("span", { "data-part": `look-count-${i + 1}` });
      const count = (el, out, holds) => { const n = countLine(el.value, holds); out.textContent = n.text; out.style.color = n.over ? "var(--warn)" : ""; };
      const cam = h("textarea", { rows: 2, "aria-label": `Cut ${i + 1} camera`, oninput: () => { c.camera = cam.value; count(cam, camCount, CAMERA_HOLDS); } }, c.camera);
      const ang = h("input", { value: c.angle, maxlength: 80, placeholder: "eye level", "aria-label": `Cut ${i + 1} camera angle`, oninput: () => { c.angle = ang.value; } });
      const act = h("textarea", { rows: 2, "aria-label": `Cut ${i + 1}: what happens`, oninput: () => { c.action = act.value; } }, c.action);
      // How it looks (plan section 25, step 5a): what is seen standing still. Empty, the prompt is built as it was before.
      const lk = h("textarea", { rows: 2, placeholder: "low mist lit from behind; wet stone and moss on the steps", "aria-label": `Cut ${i + 1}: how it looks`, oninput: () => { c.look = lk.value; count(lk, lookCount, LOOK_HOLDS); } }, c.look || "");
      count(cam, camCount, CAMERA_HOLDS); count(lk, lookCount, LOOK_HOLDS);
      const was = (fresh.was && fresh.was.cuts[i]) || {};
      const moments = (c.moments || []).map((m, k) => {
        const at = h("input", { type: "number", min: 0, max: 15, step: 0.5, value: m.at, "aria-label": `Cut ${i + 1}, moment ${k + 1} at, seconds`, oninput: () => { m.at = Number(at.value); } });
        const what = h("textarea", { rows: 2, "aria-label": `Cut ${i + 1}, moment ${k + 1}: what happens`, oninput: () => { m.action = what.value; } }, m.action);
        return h("div", { cls: "ads-moment", style: { display: "grid", gap: "4px", paddingLeft: "12px", borderLeft: "2px solid var(--line)" } },
          h("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, h("p", { cls: "t-body", style: { flex: 1 } }, `Moment ${k + 1} in this take`),
            btn("Take this moment out", { quiet: true, onclick: () => { c.moments.splice(k, 1); draw(); ask(); } })),
          field("At, s", at), field("What happens", what));
      });
      const room = nextMomentAt(c, endOf(i));
      return h("div", { cls: "ads-cutrow" }, h("div", { style: { display: "flex", alignItems: "center", gap: "8px" } }, h("p", { cls: "t-card", style: { flex: 1 } }, `Camera cut ${i + 1}`),
          cuts.length > 1 ? btn("Take this cut out", { quiet: true, onclick: () => { cuts.splice(i, 1); cuts[0].start = 0; alsoBefore((w) => { w.splice(i, 1); return w; }); draw(); paintTapes(); ask(); } }) : null),
        h("div", { cls: "three" }, field(i === 0 ? "Starts at 0 s" : "Starts at, s", start), field("Framing", select(null, SIZES, c.size, (v) => { c.size = v; }, `Cut ${i + 1} framing`)), field("Camera", cam, h("span", {}, i === 0 ? `${CAMERA_HELP} ` : "", camCount))),
        newTape(`cut${i + 1}.camera`, was.camera),
        field("Camera angle", ang, i === 0 ? "Where the camera looks from: low angle, high angle, over the shoulder. Leave it empty for eye level." : null),
        field("What happens", act), newTape(`cut${i + 1}.action`, was.action),
        field("How it looks", lk, h("span", {}, i === 0 ? `${LOOK_HELP} ` : "", lookCount)), newTape(`cut${i + 1}.look`, was.look),
        ...moments,
        room != null && (c.moments || []).length < 8 ? h("div", {}, btn("Add a moment in this take", { icon: "plus", quiet: true, onclick: () => { c.moments = [...(c.moments || []), { at: room, action: "" }]; draw(); } }),
          h("p", { cls: "t-meta" }, "A moment happens at its time inside this one continuous shot. The camera stays in the same take.")) : null);
    }),
    cuts.length < 3 ? h("div", {}, btn("Add a camera cut", { icon: "plus", onclick: () => { cuts.push({ start: Math.max(0.5, Math.min(Number(length.value) - 1, Number(cuts[cuts.length - 1].start) + 3)), size: "MS", angle: "", camera: "static", subject: "", action: "", look: "", moments: [] }); alsoBefore((w) => [...w, { action: "", look: "", camera: "static", moments: [] }]); draw(); } }),
      h("p", { cls: "t-meta" }, "A camera cut is a new shot inside the clip: the actual cut time can vary.")) : null].filter(Boolean));
  draw();
  // placement: each person's side of the frame and look, each thing's state as the shot opens, whose earlier state ends here
  const contRows = continuityRows(sh, S.data.project.library);
  const cross = h("input", { type: "checkbox", checked: !!sh.crosses_line, "aria-label": "Crosses the line on purpose" });
  const tick = (input, label, help) => h("label", { cls: "ads-tick" }, input, h("span", { cls: "t-body" }, label, help ? h("span", { cls: "t-meta", style: { display: "block" } }, help) : null));
  const cont = contRows.length ? h("div", { cls: "ads-cutrow", "data-part": "continuity" }, h("p", { cls: "t-card" }, "Placement, whole shot"),
    h("p", { cls: "t-meta" }, "Where each one is, faces and looks for the whole shot, and how each thing is. It adds placement words only, never a cut."),
    ...contRows.map((r) => {
      const ends = tick(h("input", { type: "checkbox", checked: r.ends, "aria-label": `The earlier state of ${r.name} ends here`, onchange: (ev) => { r.ends = ev.target.checked; } }),
        "The earlier state ends here", `${r.name} is back as the Library picture shows it from this shot on.`);
      const path = h("input", { value: r.path, maxlength: 200, placeholder: "climbs the steps away from the camera", "aria-label": `How ${r.name} moves`, oninput: () => { r.path = path.value; } });
      const pathField = field(`${r.name}, path`, path, PATH_HELP);
      if (r.kind === "person") {
        const look = h("input", { value: r.look, maxlength: 80, placeholder: "toward frame left, down at the floor", "aria-label": `Where ${r.name} looks`, oninput: () => { r.look = look.value; } });
        const face = h("input", { value: r.facing, maxlength: 120, placeholder: "away from the camera then frame left", "aria-label": `Which way ${r.name} faces`, oninput: () => { r.facing = face.value; } });
        const view = h("input", { value: r.view, maxlength: 120, placeholder: "back then three-quarter", "aria-label": `How the camera sees ${r.name}`, oninput: () => { r.view = view.value; } });
        const things = handChoices(contRows);
        const hands = things.length > 2 ? h("div", { style: { display: "grid", gap: "4px" } },
          h("div", { style: { display: "grid", gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", gap: "8px", alignItems: "start" } },
            field(`${r.name}, right hand`, select(null, things, r.right || "", (v) => { r.right = v; }, `What ${r.name} holds in the right hand`)),
            field(`${r.name}, left hand`, select(null, things, r.left || "", (v) => { r.left = v; }, `What ${r.name} holds in the left hand`))),
          h("span", { cls: "t-meta dimmer" }, HANDS_HELP)) : null;
        return h("div", { style: { display: "grid", gap: "8px" } },
          h("div", { style: { display: "grid", gridTemplateColumns: "minmax(0, 1fr) minmax(0, 2fr)", gap: "8px" } },
            field(`${r.name}, side of the frame`, select(null, SIDE_CHOICES, r.side, (v) => { r.side = v; }, `Side of the frame for ${r.name}`)),
            field(`${r.name} looks`, look)),
          field(`${r.name} faces`, face, FACING_HELP), field(`The camera sees ${r.name} from`, view, VIEW_HELP), hands, pathField, ends);
      }
      const state = h("input", { value: r.state, maxlength: 300, placeholder: "one corner torn", "aria-label": `State of ${r.name} as the shot opens`, oninput: () => { r.state = state.value; } });
      return h("div", { style: { display: "grid", gap: "8px" } },
        field(`${r.name}, as the shot opens`, state, "Only when it differs from its Library picture. It holds in the later shots of the scene until one says otherwise."), pathField, ends);
    }),
    tick(cross, "Crosses the line on purpose", "The camera goes to the other side of the line between the people: left and right swap on screen.")) : null;
  const fields = () => {
    const data = shotFields({ length: length.value, opens: opens.value, sound: sound.value, music: music.value, purpose: purpose.input.value, lines: parseLines(lines.value),
      narration: narr.value.split("\n").map((r) => r.trim()).filter(Boolean), cuts, continuity: contRows.length ? continuityFields(contRows, cross.checked) : null });
    const changed = directions.filter(({key,input}) => input.value !== (sh.direction?.[key] || ""));
    if (changed.length) data.direction = Object.fromEntries(changed.map(({key,input}) => [key,input.value]));
    return data;
  };
  // What H3 will read: asked for a moment after you stop typing; the newest answer wins, and an answer that cannot be built yet keeps the last prompt.
  // Two tabs (F9, F17): The clip, and The still, each with the words in force and where they come from (the same line as the run card).
  const said = h("div", { cls: "ads-prompt ads-scroll", role: "group", tabindex: 0, "aria-label": "What H3 will read", style: { whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: "40vh" } }, "Reading the shot...");
  const where = h("p", { cls: "t-meta" }), checks = h("div", { style: { display: "grid", gap: "4px" } });
  const mark = h("p", { cls: "t-meta", "data-part": "read-mark", style: { color: "var(--warn)" }, hidden: true });
  // Tidy the fields (Phase 2, step 1): every box that holds an H3 label, as the server's tidy does it, and what it did
  const tidySaid = h("div", { "data-part": "tidy-said", style: { display: "grid", gap: "4px" } });
  const tidyNow = () => {
    const t = tidyFields({ sound: sound.value, music: music.value, opens: opens.value, narration: narr.value.split("\n"),
      cuts: cuts.map((c) => ({ action: c.action, moments: (c.moments || []).map((m) => ({ action: m.action })) })) });
    sound.value = t.fields.sound; music.value = t.fields.music; opens.value = t.fields.opens; narr.value = t.fields.narration.join("\n");
    cuts.forEach((c, i) => { c.action = t.fields.cuts[i].action; (c.moments || []).forEach((m, k) => { m.action = t.fields.cuts[i].moments[k].action; }); });
    draw(); counts(); calm();
    const heldRow = t.held ? h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } },
      btn("Use it in Music", { quiet: true, title: "Put this line in Music in place of its words", onclick: () => { music.value = t.held; counts(); calm(); heldRow.replaceChildren(h("p", { cls: "t-meta" }, "Music now holds the line from Sound in place of its words. Read it above, then save.")); ask(); } }),
      btn("Leave it out", { quiet: true, onclick: () => { calm(); heldRow.replaceChildren(h("p", { cls: "t-meta" }, "The music line from Sound is left out.")); } })) : null;
    tidySaid.replaceChildren(...(t.notes.length ? t.notes : ["There was nothing to tidy."]).map((n) => h("p", { cls: "t-meta" }, n)), ...(heldRow ? [heldRow] : []));
    ask();
  };
  const tidyButton = (labels) => ((labels || []).length ? [h("div", { "data-part": "tidy" }, btn("Tidy the fields", { quiet: true, title: `Take H3's labels out of ${labels.join(", ")}`, onclick: tidyNow }))] : []);
  let asked = 0, timer = null, tab = opts.tab === "still" ? "still" : "clip", last = null;
  // Kept words (plan section 25, step 5c): drawn from each preview's `kept` (paintKept, set below, once its presses exist);
  // what a press said stays in keptSaid while the entries are drawn again
  const keptPart = h("div", { cls: "ads-cutrow", "data-part": "kept-words", hidden: true });
  const keptSaid = h("div", { "data-part": "kept-said", style: { display: "grid", gap: "4px" } });
  let paintKept = () => {}, onPaint = null;  // onPaint: said once, from the next answer (what Undo did)
  // Words from Direct every shot (plan section 25, step 6): drawn from each preview's `drafts` (paintDrafts, set below).
  // `fromDraft`: the draft whose words are in the boxes now, unsaved; Save sends its id, and the server marks it used.
  // `fromDirect`: the boxes hold Direct the shot's answer (or Direct it again's), unsaved; Save sends who wrote it and what
  // it cost ({ai, cost}, for the label), and the server keeps it as a used draft, so Direct every shot knows the shot was
  // directed and does not charge for it again (page review I1).
  const draftsPart = h("div", { "data-part": "word-drafts", hidden: true, style: { display: "grid", gap: "8px" } });
  const draftsSaid = h("div", { "data-part": "drafts-said", style: { display: "grid", gap: "4px" } });
  // the note at the top while words wait (page review N1): the drafts sit far down, under Direct the words
  const draftsNote = h("div", { cls: "ads-cutrow", "data-part": "drafts-note", hidden: true, style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" } },
    h("p", { cls: "t-body", style: { flex: "1 1 240px", minWidth: 0 } }, DRAFTS_NOTE),
    btn(DRAFTS_SHOW, { quiet: true, onclick: () => draftsPart.scrollIntoView?.({ block: "start" }) }));
  let paintDrafts = () => {}, fromDraft = null, fromDirect = null;
  // The craft notes (plan section 25, step 4): what the preview reads in the shot as typed, each with its fix and Not for
  // this shot. Advice only: a press here quiets a note for this shot (it changes no prompt) and saves nothing else.
  const craftBand = h("div", { cls: "ads-cutrow", "data-part": "craft-notes", hidden: true });
  const quietIt = async (rules, quiet) => {
    try { await post("/ads/api/shot/quiet", { name: S.name, id: sh.id, rules, ...(quiet === false ? { quiet: false } : {}) }); }
    catch (e) { toast(e.message, "bad"); return; }
    ask(); reload();
  };
  const paintCraft = (pv) => {
    const notes = pv.craft || [], quiet = pv.quiet || [];
    craftBand.hidden = !notes.length && !quiet.length;
    craftBand.replaceChildren(...(craftBand.hidden ? [] : [h("p", { cls: "t-card" }, "Craft notes"),
      h("p", { cls: "t-meta" }, BAND_LINE),
      ...notes.map((n) => h("div", { cls: "ads-craftnote", style: { display: "flex", gap: "8px", alignItems: "flex-start", flexWrap: "wrap" } },
        icon("dot", 16), h("p", { cls: "t-body", style: { flex: "1 1 240px", minWidth: 0 } }, bandText(n)),
        btn(NOT_FOR, { quiet: true, title: notForTitle(n.rule), onclick: () => quietIt([n.rule]) }))),
      // each quiet note is named and said again on its own press
      ...quiet.map((r) => h("div", { style: { display: "flex", gap: "8px", alignItems: "center", flexWrap: "wrap" } }, h("p", { cls: "t-meta" }, quietLine(r)),
        btn(SAY_AGAIN, { quiet: true, title: "Say this note for this shot again", "aria-label": `${SAY_AGAIN}: ${quietWord(r)}`, onclick: () => quietIt([r], false) })))]));
  };
  const tabs = [["clip", "The clip"], ["still", "The still"]].map(([k, label]) => h("button", { cls: "ads-chip", type: "button", "data-tab": k, "aria-pressed": String(tab === k),
    onclick: () => { tab = k; tabs.forEach((x) => x.setAttribute("aria-pressed", String(x.getAttribute("data-tab") === tab))); if (last) paint(last); drawHand(); } }, label));
  const tabRow = h("div", { role: "group", "aria-label": "Which prompt to show", style: { display: "flex", gap: "8px", flexWrap: "wrap" } }, tabs);
  const ltxPreview = h("p", {cls:"t-body",style:{overflowWrap:"anywhere"}}, "Reading the shot…");
  const paint = (pv) => {
    ltxPreview.textContent = pv.ltx_prompt || "Open the clip card for the LTX prompt.";
    last = pv;
    paintCraft(pv);
    paintKept(pv);
    paintDrafts(pv);
    if (onPaint) { const f = onPaint; onPaint = null; f(pv); }
    if (hand.open && !handParts.area) drawHand(); else sayHand();  // the hand section reads the same answer: its line, the build and the diff
    opensHelp.textContent = opensNote(pv);
    if (tab === "still") {
      const s = pv.still || {};
      said.replaceChildren(s.text || "");
      where.textContent = s.in_force ? [hereLine(s.in_force), s.ticks_line, opensOnStill(pv) ? "This clip starts on this still: the opening is read here." : ""].filter(Boolean).join(" ")
        : (s.error || "The still cannot be read just now.");
      checks.replaceChildren();
      return;
    }
    said.replaceChildren(...promptParts(pv.text).map((x) => x.cut ? h("span", { cls: "ads-cutmark t-body", style: { display: "block", margin: "8px 0", padding: "2px 8px", backgroundColor: "var(--tape)", color: "var(--tape-ink)" } }, cutWord(x.at)) : x.text));
    where.textContent = hereLine(pv.in_force);
    checks.replaceChildren(...[...(pv.checks || []), ...(pv.warnings || [])].map((w) => h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, w)),
      ...tidyButton(pv.labels), tidySaid);
  };
  // each read says it is coming and clears the old error; a length the browser cannot read is never sent (it would be 0)
  ask = () => {
    clearTimeout(timer);
    const st = readState(lengthOf(length.value, !!(length.validity && length.validity.badInput)) === null ? "bad_length" : "reading");
    where.textContent = st.line;
    if (!st.send) { asked++; mark.textContent = st.mark; mark.hidden = !last; return; }  // the old prompt stays on screen: marked
    timer = setTimeout(async () => {
      const n = ++asked;
      try {
        const pv = await post("/ads/api/shot/clip_preview", { name: S.name, id: sh.id, fields: fields() });
        if (n !== asked) return;
        if (pv.error) {
          const e = readState("error", pv.error);
          where.textContent = e.line;
          mark.textContent = e.mark; mark.hidden = !last;
          const ll = labelLine(pv.labels);
          checks.replaceChildren(...(ll ? [h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, ll)] : []), ...tidyButton(pv.labels), tidySaid);
          return;
        }
        mark.hidden = true;
        paint(pv);
      } catch (e) { if (n === asked) where.textContent = "The prompt could not be read just now. It is built again when the clip is made."; }
    }, 450);
  };
  // Write the prompt by hand (plan section 25, step 5b; decision 4: kept, closed by default). For what the fields cannot
  // hold: it shows the prompt the app builds (for the tab above, the clip or the still), your wording beside it word by
  // word, and Use this as the prompt, which keeps it in the shot's one slot as your wording (prompter/accept, source
  // "hand"). It is held against the shot as saved, so it waits while the boxes hold unsaved changes. A Save that would
  // make it out of date asks first (the band). Nothing here starts a run.
  // one box per tab (the reviews of 5b: a look at the other tab never throws away what was written); `asked`: the sentence
  // Use said before it takes the place of other words in force (handReplaces), so the next press goes on; `notes`: what the
  // Accept said of the wording (fields missing or out of H3's order, a spoken line changed), as the drawer showed them
  const hand = { open: false, kind: null, texts: { clip: null, still: null }, f: null, said: "", bad: false, asked: "", notes: [] };
  const handPart = h("div", { cls: "ads-cutrow", "data-part": "by-hand" });
  const handParts = {};
  const handFor = () => (tab === "still" ? (last && last.still && last.still.in_force) || null : (last && last.in_force) || null);
  let startFields = null;  // the fields as the dialog opened: the hand prompt is held against the shot as saved
  const dirty = () => startFields !== null && JSON.stringify(fields()) !== startFields;
  const sayHand = () => {
    const p = handParts;
    if (!hand.open || !p.area) return;
    const f = handFor();
    hand.f = f;
    const built = f ? String(f.built ?? "") : "";
    p.now.textContent = f ? `H3 reads now: ${hereLine(f)}` : "Reading the shot...";
    const kept = f && f.accepted && byHand(f.accepted) && f.accepted.stale ? f.accepted : null;
    // your wording that Undo my wording took out (the preview's hand_undone): offered back, to start from; nothing is used.
    // Once the box holds it, the offer is not said again (the page review of the section 25 fixes, 6)
    const undone = !kept && !(f && f.source === "prompter" && byHand(f.accepted)) && last && last.hand_undone ? last.hand_undone[hand.kind] || null : null;
    const gone = undone && p.area.value.trim() !== String(undone.text || "").trim() ? undone : null;
    const startFrom = (text) => btn(HAND_BACK, { quiet: true, onclick: () => { p.area.value = text; hand.texts[hand.kind] = text; hand.asked = ""; hand.said = ""; hand.bad = false; hand.notes = []; sayHand(); } });
    p.kept.replaceChildren(...(kept ? [h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, `${kept.label}: written for an earlier version of this shot, so it is not used. It is kept here.`),
      h("div", {}, startFrom(kept.text))]
      : gone ? [h("p", { cls: "t-meta" }, handUndoneLine(gone)), h("div", {}, startFrom(gone.text))] : []));
    const dd = wordDiff(built, p.area.value);
    const col = (title, list, cls) => h("div", { cls: "col" }, h("p", { cls: "t-meta" }, title),
      h("div", { cls: "text ads-scroll", tabindex: 0, role: "group", "aria-label": title }, list.map((x) => (/^\n+$/.test(x.t) ? h("br") : [x.same ? x.t : h("span", { cls }, x.t), " "]))));
    p.diff.replaceChildren(h("div", { cls: "ads-diff" }, col("Built by the app", dd.left, "gone"),
      col(dd.tooLong ? "Your wording" : `Your wording: ${dd.added} new word${dd.added === 1 ? "" : "s"}, ${dd.removed} gone`, dd.right, "new")));
    const now = p.area.value.trim(), same = now === built.trim(), empty = !now, wait = dirty();
    const mine = !!f && f.source === "prompter" && byHand(f.accepted);  // your wording written by hand is what H3 reads
    const inForce = mine && now === String(f.text || "").trim();
    if (hand.asked && hand.asked !== handReplaces(f)) hand.asked = "";  // the words in force changed since it asked
    p.use.disabled = !f || same || empty || wait || inForce;
    p.use.querySelector("span").textContent = hand.asked ? HAND_GO : "Use this as the prompt";
    p.row.replaceChildren(p.use, ...(mine ? [p.undo] : []));
    p.why.textContent = hand.said || (wait ? HAND_DIRTY : !f ? "" : empty ? "Write the prompt first." : same ? "This is the built prompt: there is nothing of yours to keep."
      : inForce ? "This is your wording H3 reads now." : hand.asked ? hand.asked : "One press keeps it. Nothing is made until you press Make.");
    p.why.style.color = hand.bad || wait || (hand.asked && !hand.said) ? "var(--warn)" : "";
    p.notes.replaceChildren(...hand.notes.map((w) => h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, w)));
  };
  const drawHand = () => {
    const fold = btn("Write the prompt by hand", { quiet: true, icon: hand.open ? "down" : "chev", onclick: () => { hand.open = !hand.open; drawHand(); } });
    fold.setAttribute("aria-expanded", String(hand.open));
    Object.keys(handParts).forEach((k) => delete handParts[k]);
    const head = h("div", {}, fold);  // the fold sits at the left, as every button in the dialog does
    if (!hand.open) { handPart.replaceChildren(head); return; }
    const f = handFor();
    if (hand.kind !== tab) { hand.kind = tab; hand.said = ""; hand.bad = false; hand.asked = ""; hand.notes = []; }
    if (hand.texts[tab] == null && f) hand.texts[tab] = handStart(f);  // what was written on this tab stays, also after a look at the other
    if (hand.texts[tab] == null) { hand.f = null; handPart.replaceChildren(head, h("p", { cls: "t-meta" }, "Reading the shot...")); return; }
    const area = h("textarea", { cls: "ads-prompt-edit", rows: 9, spellcheck: "false", "aria-label": "The prompt, written by hand" }, hand.texts[tab]);
    // typing here is not a change to the fields: it is not read as one (no new preview, no band to calm)
    const own = (ev) => { ev.stopPropagation(); hand.texts[hand.kind] = area.value; hand.said = ""; hand.bad = false; hand.asked = ""; hand.notes = []; sayHand(); };
    area.addEventListener("input", own);
    area.addEventListener("change", (ev) => ev.stopPropagation());
    const use = btn("Use this as the prompt", { onclick: async () => {
      const g = handFor(), kind = hand.kind;
      if (!g || dirty()) return;
      // other words in force (the prompt accepted in the Prompter, wording typed on an earlier run): said first, and the
      // next press goes on (step 2's rule: every change that would drop your words asks first)
      const rep = handReplaces(g);
      if (rep && hand.asked !== rep) { hand.asked = rep; hand.said = ""; sayHand(); return; }
      use.disabled = true;
      try {
        const r = await post("/ads/api/prompter/accept", { name: S.name, kind, id: sh.id, text: area.value, built: g.built, source: "hand" });
        hand.said = `Kept as your wording for the ${kind}. H3 reads it until the shot is saved with other words.`; hand.bad = false; hand.asked = "";
        hand.notes = (r && Array.isArray(r.warnings) ? r.warnings : []).map(String).filter((w) => w.trim());
        toast(`${sh.id}: your wording is kept for the ${kind}`);
        await reload(); ask();
        if (ui.makeClip) openClip(ctx, sh, ui.makeClip.quality);
        if (ui.makeStill) openStill(ctx, sh, keepOf(ui.makeStill));
      } catch (e) { hand.said = e.message; hand.bad = true; }
      sayHand();
    } });
    // Undo my wording (shown while your wording written by hand is what H3 reads): the prompt kept before it comes back, or
    // the built prompt; the wording stays in the box above
    const undo = btn(HAND_UNDO, { quiet: true, title: HAND_UNDO_TITLE, onclick: async () => {
      const kind = hand.kind;
      undo.disabled = true;
      try {
        await post("/ads/api/prompter/undo", { name: S.name, kind, id: sh.id });
        hand.said = `Your wording for the ${kind} is taken out of use; it stays in the box. What H3 reads now is said above.`; hand.bad = false; hand.asked = ""; hand.notes = [];
        toast(`${sh.id}: your wording is taken out for the ${kind}`);
        await reload(); ask();
        if (ui.makeClip) openClip(ctx, sh, ui.makeClip.quality);
        if (ui.makeStill) openStill(ctx, sh, keepOf(ui.makeStill));
      } catch (e) { hand.said = e.message; hand.bad = true; }
      undo.disabled = false;
      sayHand();
    } });
    Object.assign(handParts, { area, use, undo, now: h("p", { cls: "t-meta" }), kept: h("div", { style: { display: "grid", gap: "4px" } }), diff: h("div"), why: h("p", { cls: "t-meta" }),
      row: h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap", alignItems: "center" } }, use), notes: h("div", { style: { display: "grid", gap: "4px" } }) });
    handPart.replaceChildren(head,
      h("p", { cls: "t-meta" }, `${tab === "still" ? "The still's" : "The clip's"} prompt, as the tab above shows. ${HAND_HELP}`),
      handParts.now, handParts.kept, area, handParts.diff, handParts.row, handParts.why, handParts.notes);
    sayHand();
  };
  drawHand();
  // Direct the words (plan section 25, step 5a): the AI writes the shot's own words into these boxes, by one of two presses.
  // Refine in the film's look rewrites what happens, how it looks, the opening, the sound and the music; Direct the shot
  // writes what happens, how it looks and the camera of each cut, and may write the sound. Save the shot is the only
  // write; nothing queues.
  const want = h("input", { maxlength: 400, placeholder: "quieter, more rain on the roof tiles", "aria-label": "What you want from the new words" });
  const STEPS = ["style", "direct"];
  const passWhy = Object.fromEntries(STEPS.map((k) => [k, h("p", { cls: "t-meta", "data-part": `pass-line-${k}` }, passLine(k, null))]));
  // the Promptor's director handbook, for Refine in the film's look: read at run time from its copy on this computer
  const handbook = h("input", { type: "checkbox", checked: true, "aria-label": "Use the director's handbook" });
  const handbookHelp = h("span", {}, "Refine in the film's look reads the handbook from the MiniMax H3 Promptor's copy on this computer.");
  // the look the words are written for: the film's, the one every prompt states (plan section 25, step 3). A shot that had
  // its own Prompter style is told so once in this browser: before its first press, and with that press's answer.
  const wordsLook = h("p", { cls: "t-meta", "data-part": "words-look" });
  const ownKey = `own-style|${S.name}|${sh.id}`;
  let lookNow = null;
  const sayLook = (look) => { lookNow = look || lookNow; wordsLook.textContent = [lookLine(lookNow), lookNow && lookNow.note && !saidOnce(ownKey) ? lookNow.note : ""].filter(Boolean).join(" "); };
  const wordsSaid = h("div", { style: { display: "grid", gap: "4px" } });
  let wordsCloud = null;
  // a paid press is made on a price: while the server counts what one press sends, both presses wait (review of step 3)
  let counting = false, writing = false;
  const passBtn = {};
  // Direct it again (step 6), under the words from Direct every shot: Direct the shot's own press, with the same line
  // (the AI and, for a cloud model, what one press costs), so a second charge is never made without its price in sight
  const againWhy = h("p", { cls: "t-meta", "data-part": "again-line" });
  const sayAgain = () => { againWhy.textContent = passWhy.direct.textContent; };
  const hold = () => { [...STEPS, "again"].forEach((k) => { if (passBtn[k]) passBtn[k].disabled = counting || writing; }); sayAgain(); };
  // the AI chosen in Settings, and what one press of each sends and costs as the server counts it (the request itself), before the press
  const whichAi = () => ctx.get("/ads/api/prompter/styles").then(async (lib) => {
    wordsCloud = (lib && lib.cloud) || null;
    const pt = (lib && lib.promptor) || null;
    if (pt && !pt.ok) handbookHelp.textContent = pt.why || "The handbook's copy was not found on this computer: Refine in the film's look works from the Studio's own rules.";
    counting = !!(wordsCloud && wordsCloud.price); hold();
    STEPS.forEach((k) => { passWhy[k].textContent = passLine(k, wordsCloud, counting ? null : ""); });  // null: being counted
    sayAgain();  // Direct it again's line says the same, while it is counted too (review of step 6)
    let r = null, failed = "";
    try { r = await post("/ads/api/prompter/passes", { name: S.name, kind: "words", id: sh.id, fields: fields(), handbook: handbook.checked }); } catch (e) { failed = e.message || "the server did not answer"; }
    counting = false; hold();
    if (r) sayLook(r.look);
    // a count that failed, a press that cannot be counted (no words yet) or a count for another AI: said, and the press is open
    const other = r && wordsCloud && wordsCloud.model && r.ai !== wordsCloud.model ? OTHER_AI : "";
    if (wordsCloud) STEPS.forEach((k) => { passWhy[k].textContent = passLine(k, wordsCloud, wordsCloud.price ? priceWords(r && r[k]) : "", failed || (r && r.why && r.why[k]) || other); });
    sayAgain();
  }).catch(() => { counting = false; hold(); });
  const copyCuts = (cs) => cs.map((c) => ({ ...c, moments: (c.moments || []).map((m) => ({ ...m })) }));
  const tapes = { opens: h("div"), sound: h("div"), music: h("div") };
  const paintTapes = () => Object.entries(tapes).forEach(([k, el]) => el.replaceChildren(...[newTape(k, fresh.was && fresh.was[k])].filter(Boolean)));
  let lastSaid = [];
  const putBackNow = () => {
    const was = fresh.was;
    if (!was) return;
    cuts = putBack(cuts, was); opens.value = was.opens; sound.value = was.sound; music.value = was.music; fresh = { keys: [], was: null }; lastSaid = []; fromDraft = null; fromDirect = null;
    draw(); paintTapes(); counts(); ask(); wordsSaid.replaceChildren(); keptSaid.replaceChildren(); draftsSaid.replaceChildren();
  };
  const press = async (step) => {
    if (counting) return;
    writing = true; hold();
    wordsSaid.replaceChildren(h("p", { cls: "t-meta" }, wordsCloud ? `${wordsCloud.name} is writing. This can take a minute.` : "The local AI is writing. This takes a few seconds."));
    try {
      const r = await post("/ads/api/shot/refine_words", { name: S.name, id: sh.id, step, want: want.value, fields: fields(), ai: aiShown(wordsCloud), ...(step === "style" ? { handbook: handbook.checked } : {}) });
      const was = fresh.was || { opens: opens.value, sound: sound.value, music: music.value, cuts: copyCuts(cuts) };  // the words before the first unsaved answer
      cuts = withWords(cuts, r.words);
      if (typeof r.words.opening === "string") opens.value = r.words.opening;
      if (typeof r.words.sound === "string") sound.value = r.words.sound;
      if (typeof r.words.music === "string") music.value = r.words.music;
      const keys = changedBoxes(was, nowWords());
      fresh = keys.length ? { keys, was } : { keys: [], was: null };
      fromDraft = null; draftsSaid.replaceChildren();  // these are new words: no draft's words are in the boxes now
      // Direct the shot's words, saved, are kept as directed (the label: who wrote them, what they cost); a refine's are not
      fromDirect = step === "direct" ? { ai: (r.ai && (r.ai.name || r.ai.model)) || "the local AI", cost: r.ai && typeof r.ai.cost === "number" ? r.ai.cost : null } : null;
      draw(); paintTapes(); counts(); ask();
      sayLook(r.look);
      const said = wordsLook.textContent;
      markSaid(ownKey);  // the note about the shot's own style has been said with an answer: not again in this browser
      wordsLook.textContent = lookLine(lookNow);
      const check = (r.check || []).filter((c) => c && c.text);
      lastSaid = [h("p", { cls: "t-body" }, fresh.keys.length ? refineLine(fresh.keys.includes("opens") ? last : null) : "The AI's answer leaves every box as it was."),
        said !== wordsLook.textContent ? h("p", { cls: "t-meta" }, lookNow.note) : null,
        ...(r.kept || []).map((n) => h("p", { cls: "t-meta" }, `Camera cut ${n} keeps its words: it places a spoken line.`)),
        r.ai ? h("p", { cls: "t-meta" }, usedLine(r.ai)) : null,
        ...(r.warnings || []).map((w) => h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, w)),
        check.length ? h("div", { "data-part": "directors-check", style: { display: "grid", gap: "2px" } }, h("p", { cls: "t-card" }, "Director's check"),
          h("p", { cls: "t-meta" }, "Advice on the prompt the new words build. It never stops a run."),
          ...check.map((c) => h("p", { cls: "t-meta", style: c.ok ? {} : { color: "var(--warn)" } }, c.text))) : null,
        fresh.was ? h("div", {}, btn("Put the earlier words back", { quiet: true, onclick: putBackNow })) : null].filter(Boolean);
      wordsSaid.replaceChildren(...lastSaid);
    } catch (e) {  // a press that failed changed nothing: the last answer's notes and Put back stay while its words are in the boxes (review of 5a)
      wordsSaid.replaceChildren(h("p", { cls: "t-body", style: { color: "var(--warn)" } }, pressError(e.message)), ...(fresh.was ? lastSaid : []));
      whichAi();  // another AI chosen meanwhile: its line is shown before the next press
    }
    writing = false; hold();
  };
  passBtn.style = btn("Refine in the film's look", { title: "Rewrite what happens, how it looks, the opening, the sound and the music in the film's look; any camera words go to Camera. Nothing is saved until you press Save the shot.", onclick: () => press("style") });
  passBtn.direct = btn("Direct the shot", { title: "Write what happens, how it looks and the camera of each cut, and the sound if it has more to say. Nothing is saved until you press Save the shot.", onclick: () => press("direct") });
  passBtn.again = btn(DRAFT_AGAIN, { quiet: true, title: DRAFT_AGAIN_TITLE, onclick: () => press("direct") });
  handbook.addEventListener("change", () => { if (wordsCloud) whichAi(); });  // the handbook is part of what a press sends: counted again
  // Kept words (plan section 25, step 5c): each prompt accepted in the Prompter for this shot, as saved, by its label and
  // where it stands. Put its words in the boxes reads only (shot/kept_words) and fills the boxes, marked, unsaved, as Direct
  // the words does: Save the shot is the only write, and it asks before the kept prompt stops being used. Use the fields
  // instead (prompter/set_aside, against the prompt shown) and Undo (prompter/undo) change what H3 reads for this shot.
  const warnLine = (t) => h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, t);
  const afterKept = async () => {
    await reload(); ask();
    if (ui.makeClip) openClip(ctx, sh, ui.makeClip.quality);
    if (ui.makeStill) openStill(ctx, sh, keepOf(ui.makeStill));
  };
  const putKept = async (b) => {
    b.disabled = true;
    try {
      const r = await post("/ads/api/shot/kept_words", { name: S.name, id: sh.id });
      const got = (r && r.words && Array.isArray(r.words.cuts)) ? r.words : null;
      if (!got) { keptSaid.replaceChildren(...((r && r.notes) || []).map(warnLine)); return; }
      if (got.cuts.length !== cuts.length) {
        keptSaid.replaceChildren(warnLine(`The kept prompt has ${got.cuts.length} cut${got.cuts.length === 1 ? "" : "s"} and the boxes have ${cuts.length}. Press Cancel to go back to the shot as saved, then press again.`));
        return;
      }
      const was = fresh.was || { opens: opens.value, sound: sound.value, music: music.value, cuts: copyCuts(cuts) };  // the words before the first unsaved answer
      cuts = withWords(cuts, got);
      if (typeof got.sound === "string") sound.value = got.sound;
      if (typeof got.music === "string") music.value = got.music;
      const keys = changedBoxes(was, nowWords());
      fresh = keys.length ? { keys, was } : { keys: [], was: null };
      fromDraft = null; fromDirect = null; draftsSaid.replaceChildren();  // the kept prompt's words, not a draft's, are in the boxes now
      if (tab !== "clip") tabs.find((x) => x.getAttribute("data-tab") === "clip").click();  // the words put in are the clip's: show its prompt
      draw(); paintTapes(); counts(); ask();
      keptSaid.replaceChildren(h("p", { cls: "t-body" }, fresh.keys.length ? KEPT_INTO_DONE : "Its words are the words in the boxes already: nothing changed."),
        ...((r.notes || []).map((n) => h("p", { cls: "t-meta" }, n))),
        fresh.was ? h("div", {}, btn("Put the earlier words back", { quiet: true, onclick: putBackNow })) : null);
    } catch (e) { keptSaid.replaceChildren(warnLine(pressError(e.message))); }
    finally { b.disabled = false; }
  };
  const keptPress = async (b, path, body, done) => {
    b.disabled = true;
    try {
      await post(path, { name: S.name, id: sh.id, ...body }); keptSaid.replaceChildren();
      // a line is said now; a function says it from the page read again after the press (what H3 reads then)
      if (typeof done === "function") onPaint = (pv) => toast(done(pv)); else toast(done);
      await afterKept();
    } catch (e) { onPaint = null; keptSaid.replaceChildren(warnLine(e.message)); if (e.status === 409) ask(); b.disabled = false; }
  };
  paintKept = (pv) => {
    const list = Array.isArray(pv.kept) ? pv.kept : [];
    keptPart.hidden = !list.length;
    if (!list.length) { keptPart.replaceChildren(); return; }
    keptPart.replaceChildren(h("p", { cls: "t-card" }, KEPT_HEAD), h("p", { cls: "t-meta" }, KEPT_HELP),
      ...list.map((e) => {
        const which = e.kind === "still" ? "still" : "clip";
        const into = e.into && which === "clip" ? btn(KEPT_INTO, { quiet: true, title: KEPT_INTO_TITLE, onclick: () => putKept(into) }) : null;
        const aside = e.aside_ok ? btn(KEPT_ASIDE, { quiet: true, title: KEPT_ASIDE_TITLE, label: `${KEPT_ASIDE} for the ${which}`,
          onclick: () => keptPress(aside, "/ads/api/prompter/set_aside", { kind: which, at: e.at }, (pv) => keptAsided(sh.id, which, which === "clip" ? pv.in_force : (pv.still || {}).in_force)) }) : null;
        const undo = e.aside && !e.stale ? btn(KEPT_UNDO, { quiet: true, title: `Use the kept prompt for the ${which} again`, label: `${KEPT_UNDO}: use the kept prompt for the ${which} again`,
          onclick: () => keptPress(undo, "/ads/api/prompter/undo", { kind: which }, (pv) => keptUndone(sh.id, which, (pv.kept || []).find((x) => x.kind === which))) }) : null;
        return h("div", { cls: "ads-kept", "data-kind": which, style: { display: "grid", gap: "4px" } },
          h("p", { cls: "t-body" }, keptTitle(e)),
          h("p", { cls: "t-meta", style: e.stale ? { color: "var(--warn)" } : {} }, keptState(e)),
          h("textarea", { cls: "ads-prompt-edit", rows: 5, readonly: true, spellcheck: "false", "aria-label": `${keptTitle(e)}, its words` }, e.text || ""),
          which === "still" && !e.aside ? h("p", { cls: "t-meta" }, KEPT_STILL) : null,
          into || aside || undo ? h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } }, ...[into, aside, undo].filter(Boolean)) : null);
      }), keptSaid);
  };
  // Words from Direct every shot (plan section 25, step 6; decision 2): each draft the line left for this shot, newest
  // first, by who directed it, with what, when and about what it cost. Put them in the boxes fills the boxes, marked,
  // unsaved, as Direct the words' own answer does (the draft is in the preview already: nothing is asked of the server);
  // Save the shot then sends the draft's id. Set them aside keeps it, marked (shot/words_aside). Nothing here is paid for
  // but Direct it again, which is Direct the shot's own press, with its line beside it.
  const putDraft = (d) => {
    const got = d && d.words && Array.isArray(d.words.cuts) ? d.words : null;
    if (!got) return;
    if (got.cuts.length !== cuts.length) {
      draftsSaid.replaceChildren(warnLine(`These words have ${got.cuts.length} cut${got.cuts.length === 1 ? "" : "s"} and the boxes have ${cuts.length}. Press Cancel to go back to the shot as saved, then press again.`));
      return;
    }
    const was = fresh.was || { opens: opens.value, sound: sound.value, music: music.value, cuts: copyCuts(cuts) };  // the words before the first unsaved answer
    cuts = withWords(cuts, got);
    if (typeof got.sound === "string") sound.value = got.sound;
    const keys = changedBoxes(was, nowWords());
    fresh = keys.length ? { keys, was } : { keys: [], was: null };
    fromDraft = d.id; fromDirect = null;
    keptSaid.replaceChildren();
    if (tab !== "clip") tabs.find((x) => x.getAttribute("data-tab") === "clip").click();  // the words are the shot's: show the clip's prompt
    draw(); paintTapes(); counts(); ask();
    draftsSaid.replaceChildren(h("p", { cls: "t-body" }, fresh.keys.length ? DRAFT_INTO_DONE : "These words are the words in the boxes already: nothing changed."),
      fresh.was ? h("div", {}, btn("Put the earlier words back", { quiet: true, onclick: putBackNow })) : null);
  };
  // the draft stays with the shot, marked. When its own words are in the boxes, the earlier words come back (page review
  // I2), so the boxes, the row and Save all say the same thing: a set-aside draft is not saved into the shot by mistake.
  const asideDraft = async (b, d) => {
    b.disabled = true;
    try {
      await post("/ads/api/shot/words_aside", { name: S.name, id: sh.id, draft: d.id });
      const back = fromDraft === d.id;
      if (back) putBackNow();
      draftsSaid.replaceChildren(...(back ? [h("p", { cls: "t-body" }, DRAFT_ASIDE_BACK)] : []));
      toast(`${sh.id}: the words from Direct every shot are set aside`);
      await afterKept();
    } catch (e) { draftsSaid.replaceChildren(warnLine(e.message)); b.disabled = false; }
  };
  paintDrafts = (pv) => {
    const list = Array.isArray(pv.drafts) ? pv.drafts : [];
    draftsPart.hidden = !list.length;
    draftsNote.hidden = !draftsWaiting(list);
    if (!list.length) { draftsPart.replaceChildren(); return; }
    draftsPart.replaceChildren(h("p", { cls: "t-body" }, DRAFTS_HEAD), ...(draftsOpen(list) ? [h("p", { cls: "t-meta" }, DRAFTS_HELP)] : []),
      ...list.map((d) => {
        const into = d.into ? btn(DRAFT_INTO, { quiet: true, title: DRAFT_INTO_TITLE, onclick: () => putDraft(d) }) : null;
        const aside = d.aside_ok ? btn(DRAFT_ASIDE, { quiet: true, title: DRAFT_ASIDE_TITLE, onclick: () => asideDraft(aside, d) }) : null;
        const text = draftText(d.words);
        return h("div", { cls: "ads-kept", "data-draft": d.id, style: { display: "grid", gap: "4px" } },
          h("p", { cls: "t-body" }, d.label || "Directed by the cloud AI"),
          h("p", { cls: "t-meta", style: d.status === "earlier" || d.status === "unusable" ? { color: "var(--warn)" } : {} }, draftState(d)),
          text ? h("textarea", { cls: "ads-prompt-edit", rows: 4, readonly: true, spellcheck: "false", "aria-label": `${d.label || "Directed words"}, the words` }, text) : null,
          ...((d.warnings || []).map((w) => h("p", { cls: "t-meta" }, w))),
          into || aside ? h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } }, ...[into, aside].filter(Boolean)) : null);
      }),
      draftsSaid,
      h("div", { cls: "ads-pass" }, h("div", {}, passBtn.again), againWhy));
  };
  whichAi();
  const WHY_SAVE = "Used in pictures and clips made from now on. What is already made stays as it is.";
  const why = h("span", { cls: "ads-why grow" }, WHY_SAVE);
  // Save the shot asks before it drops words (P4): the server refuses a save that would stop a fresh accepted prompt or
  // the last run's typed wording from being used, and says which; this band names them, with the owner's two choices.
  const band = h("div", { cls: "ads-cutrow", "data-part": "save-band", role: "alert", hidden: true });
  const body = h("div", { cls: "ads-words ads-scroll" },
    band,
    draftsNote,
    whyPart,  // above the band: its note goes when a purpose is typed, and the box does not move under the cursor
    craftBand,
    field("Length, seconds", length, lengthWords(sh.join, first)),
    field("As the shot opens", opens, opensHelp), tapes.opens,
    cont,
    box,
    field("Spoken lines", lines, "One line per row, written as NAME: words, or NAME (softly): words. A voice from off screen is NAME (V.O.): words. One speaker per shot."),
    field("Narration", narr, "One sentence per row. Leave it empty for no narrator."),
    field("Sound", sound, h("span", {}, "What is heard: rain, footsteps, a door. Words only: the app writes H3's labels. ", soundCount)), tapes.sound,
    field("Music", music, h("span", {}, "What music plays, if any. Leave it empty for none. ", musicCount)), tapes.music,
    h("div", { cls: "ads-cutrow", "data-part": "direct-words" }, h("p", { cls: "t-card" }, "Direct the words"),
      draftsPart,
      field("What I want", want, "One line, in your own words. The cuts, the moments, the times and the spoken lines stay as they are."),
      wordsLook,
      h("div", { cls: "ads-pass" }, h("div", {}, passBtn.style), passWhy.style, tick(handbook, "Use the director's handbook", handbookHelp)),
      h("div", { cls: "ads-pass" }, h("div", {}, passBtn.direct), passWhy.direct),
      h("p", { cls: "t-meta" }, WORDS_GO), wordsSaid),
    h("details", {cls:"ads-cutrow",open:true}, h("summary",{cls:"t-card"},"LTX-2.5 · Single shot"),
      ltxPreview, h("p",{cls:"t-meta"},"Choose consecutive shots and edit the combined prompt on the clip card.")),
    h("div", { cls: "ads-cutrow", "data-part": "h3-reads" }, h("p", { cls: "t-card" }, "Legacy · What H3 will read"), tabRow, where, mark, said, checks),
    keptPart,
    handPart);
  const shut = () => { band.hidden = true; band.replaceChildren(); };
  // a change typed after the band was shown makes another save: the band goes, and Save the shot asks again if it must.
  // A refusal under Save goes too: its cause may be gone (a length typed again, labels tidied), and Save says it again if not.
  const calm = () => { if (!band.hidden) shut(); if (why.textContent !== WHY_SAVE) { why.textContent = WHY_SAVE; why.style.color = ""; } };
  const typed = () => { calm(); counts(); ask(); sayHand(); };
  body.addEventListener("input", typed);
  body.addEventListener("change", typed);
  const save = async (use, seen) => {
    if (lengthOf(length.value, !!(length.validity && length.validity.badInput)) === null) {  // never sent as 0
      shut(); why.textContent = readState("bad_length").line; why.style.color = "var(--warn)"; return;
    }
    try {
      // every cut is sent with its angle ("" is eye level), so taking a cut out does not hand its angle to the next one; an off-screen line keeps off_screen
      // words put in from Direct every shot's draft: its id goes with the save, so the draft is marked used (step 6);
      // Direct the shot's own answer: who wrote it and its cost, so the save keeps it as directed (page review I1)
      await post("/ads/api/shot/edit", { name: S.name, id: sh.id, fields: fields(), ...(use ? { use, seen: seen || [] } : {}), ...(fromDraft ? { draft: fromDraft } : fromDirect ? { directed: fromDirect } : {}) });
      clearTimeout(timer); d.remove(); await reload(); toast(use ? `${sh.id} is saved. H3 reads the words built from its fields.` : `${sh.id} is saved`);
      // the open run cards and the Prompter show the words of the shot as it is now (F9, F12, F16); each card compares
      // the build it was drawn from with the new one, and sets aside what was typed for the old one (reopenBox)
      if (ui.makeClip) openClip(ctx, sh, ui.makeClip.quality, "saved");
      if (ui.makeStill) openStill(ctx, sh, { ...keepOf(ui.makeStill), why: "saved" });
      refreshPrompter(ctx);
    } catch (e) {
      const b = e.status === 409 && e.more ? saveBand(e.more.drops) : null;
      if (!b) {
        shut(); why.textContent = e.message; why.style.color = "var(--warn)";
        // an H3 label: Tidy the fields sits under the prompt, out of sight below the fold; it is brought into view
        if (e.status === 409 && e.more && (e.more.labels || []).length) checks.querySelector("[data-part=tidy]")?.scrollIntoView({ block: "nearest" });
        return;
      }
      band.replaceChildren(h("p", { cls: "t-body", style: { color: "var(--warn)" } }, b.lead),
        h("ul", { cls: "ads-list" }, b.lines.map((l) => h("li", {}, icon("alert", 16), h("span", {}, l)))),
        h("p", { cls: "t-meta" }, b.after),
        h("div", { style: { display: "flex", gap: "8px", flexWrap: "wrap" } },
          btn(b.buttons[0], { onclick: () => save("fields", e.more.drops) }),  // what the band showed: the server asks again if more would go by now
          btn(b.buttons[1], { quiet: true, onclick: () => { shut(); why.textContent = "Nothing was saved. The boxes keep what you typed."; why.style.color = ""; } })));
      band.hidden = false; body.scrollTop = 0;
      why.textContent = "Nothing is saved yet: choose at the top of the dialog."; why.style.color = "var(--warn)";
    }
  };
  const d = dialog(`Edit ${sh.id}`, body,
  [why, btn("Cancel", { quiet: true, onclick: () => { clearTimeout(timer); d.remove(); } }), btn("Save the shot", { main: true, onclick: () => save() })]);
  d.querySelector?.(".ads-dialog")?.classList.add("is-wide");
  startFields = JSON.stringify(fields());
  // opened from a card's Change the words: at Direct the words, where the words are changed
  if (opts.brief) want.value = opts.brief;
  if (opts.opening) {
    opens.value = opts.opening;
    opens.parentElement.dataset.part = "creative-opening";
  }
  if (opts.at) body.querySelector(`[data-part="${opts.at}"]`)?.scrollIntoView?.({ block: "start" });
  ask();
}
function removeShot(ctx, sh) {
  const { S, post, reload, toast, dialog } = ctx;
  const d = dialog(`Take ${sh.id} out of the film?`, h("div", { style: { display: "grid", gap: "8px" } },
    h("p", { cls: "t-body" }, `${sh.id} has no still and no clip, so nothing made is lost. Its plan (cuts, lines, sound) goes with it.`),
    h("p", { cls: "t-meta" }, "The script on the Story tab is not changed.")),
  [btn("Cancel", { onclick: () => d.remove() }), btn("Take it out", { main: true, onclick: async () => {
    try { await post("/ads/api/shot/remove", { name: S.name, id: sh.id }); d.remove(); S.sel = null; await reload(); toast(`${sh.id} was taken out of the film`); }
    catch (e) { d.remove(); toast(e.message, "bad"); }
  } })]);
}

import {markButton} from "./director_mark.js";
export function shotInspector(ctx, sh, info) {
  const { S, media, post, reload, toast } = ctx, d = S.data;
  if (ui.shot !== sh.id) Object.assign(ui, { shot: sh.id, still: null, take: null, makeStill: null, makeClip: null });
  if (ui.openLayout && ui.openLayout.shot === sh.id) {  // opening the card only reads: nothing is started
    const n = ui.openLayout.n;
    ui.openLayout = null;
    openStill(ctx, sh, { ...(ui.makeStill ? keepOf(ui.makeStill) : {}), pick: n });
  }
  const st = d.states.stills[sh.id], cl = d.states.clips[sh.id];
  const act = async (path, body, done) => { try { await post(path, { name: S.name, id: sh.id, ...body }); await reload(); if (done) toast(done); } catch (e) { toast(e.message, "bad"); } };
  const stills = (sh.still.versions || []).filter((v) => v.file).slice().sort((a, b) => b.n - a.n);
  const curStill = stills.find((v) => v.n === ui.still) || stills.find((v) => v.n === sh.still.approved) || stills[0] || null;
  const takes = (sh.takes || []).slice().sort((a, b) => b.n - a.n);
  const curTake = takes.find((t) => t.n === ui.take) || takes.find((t) => t.n === sh.kept) || takes[0] || null;
  const fresh = S.fresh && S.fresh.shot === sh.id;
  const list = (items, ic) => h("ul", { cls: "ads-list" }, items.map((r) => h("li", {}, icon(ic, 16), h("span", {}, r[0].toUpperCase() + r.slice(1)))));
  const file = h("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true, "aria-label": "Choose a picture file for the still", onchange: async () => {
    const f = file.files[0]; if (!f) return;
    const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });
    ui.still = null; await act("/ads/api/shot/still_upload", { filename: f.name, data }, "Your picture was added as a draft still");
  } });

  const head = sec(null, h("p", { cls: "t-card" }, sh.title || sh.action || sh.id), h("p", { cls: "t-meta t-mono", style: { margin: "2px 0 8px" } }, `${sh.id} · ${seconds(sh.length_s)} · scene ${sh.scene}`),
    h("div", { cls: "ads-kv", style: { gridTemplateColumns: "48px minmax(0, 1fr)", alignItems: "center" } }, h("span", { cls: "t-meta" }, "Still"), st.not_needed ? h("span", { cls: "t-meta" }, "Not needed") : pill(st.state),
      h("span", { cls: "t-meta" }, "Clip"), pill(cl.state)));
  const order = d.project.scenes.flatMap((sc) => sc.shots), before = order[order.indexOf(sh.id) - 1];
  const nothingMade = !(sh.still.versions || []).length && !(sh.takes || []).length;
  head.append(h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", flexWrap: "wrap", alignItems: "center" } },
    btn("Edit the shot", { title: "Change its length, cuts, spoken lines, narration and sound", onclick: () => editShot(ctx, sh) }),
    btn("Who is in it", { title: "The people and things in this shot, and who is in view when it starts", onclick: () => whoIsIn(ctx, sh) }),
    nothingMade ? btn("Take it out", { quiet: true, title: "Take this shot out of the film", onclick: () => removeShot(ctx, sh) }) : null,
    // a shot with something made goes to the bin, with its stills and clips, after a dialog that says what goes
    deleteButton("Delete the shot…", () => ctx.openDelete("shot", { id: sh.id }, () => { S.sel = null; }), `Move ${sh.id}, its stills and its clips to the bin`)));

  const stillSec = st.not_needed ? sec("Still", h("p", { cls: "t-body dim" }, noStillWord(st, before, JOIN_WORD[sh.join])),
    cl.blocked_by.length ? h("ul", { cls: "ads-list", style: { marginTop: "8px" } }, cl.blocked_by.map((r) => h("li", {}, icon("dot", 16), h("span", {}, r[0].toUpperCase() + r.slice(1))))) : null)
  : sec("Still: the shot as it should look",
    curStill ? [h("div", { cls: "ads-bigpic" }, h("img", { src: media(curStill.file, 960), alt: `Still for ${sh.id}`, cls: fresh && S.fresh.kind === "still" ? "develop" : null, decoding: "async" })),
      stepper(stills, curStill, (n) => { ui.still = n; ctx.renderInspector(false); }, "still"),
      markButton(ctx,"still",sh.id,curStill,n=>{ui.still=n;}),
      h("div", { style: { marginTop: "8px" } }, deleteButton("Delete this still", () => ctx.openDelete("still", { id: sh.id, n: curStill.n }, () => { ui.still = null; }), `Move still ${curStill.n} to the bin`)),
      stills.length > 1 ? h("div", { cls: "ads-versions", role: "group", "aria-label": "Still versions" }, stills.map((v) => h("button", { type: "button", cls: "ver", "aria-pressed": String(v.n === curStill.n),
        "aria-label": `Still ${v.n}${v.n === sh.still.approved ? ", approved" : ""}`, onclick: () => { ui.still = v.n; ctx.renderInspector(false); } },
        h("img", { src: media(v.file, 96), alt: "", loading: "lazy" }), h("span", { cls: "t-meta t-mono" }, "v" + v.n), v.n === sh.still.approved ? h("span", { cls: "tick" }, icon("check", 12)) : null))) : null,
      h("p", { cls: "t-meta", style: { marginTop: "8px" } }, [curStill.source === "upload" ? "Your own picture" : "Made here", curStill.width ? `${curStill.width} x ${curStill.height}` : null,
        curStill.provenance?.seed != null ? `seed ${curStill.provenance.seed}` : null].filter(Boolean).join(" · "))] : h("p", { cls: "t-body dim" }, "No still yet."),
    !ui.makeClip?reviewCard(ctx,sh,curStill):null,
    st.reasons.length ? h("div", { style: { marginTop: "8px" } }, h("p", { cls: "t-meta" }, "Needs redoing because"), list(st.reasons, "alert")) : null,
    st.blocked_by.length ? h("div", { style: { marginTop: "8px" } }, h("p", { cls: "t-meta" }, "Before a still can be made"), list(st.blocked_by, "dot")) : null,
    h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", flexWrap: "wrap" } },
      curStill && !renderOnly(curStill) && curStill.n !== sh.still.approved ? btn("Approve this still", { main: true, icon: "check", onclick: () => act("/ads/api/shot/still_approve", { n: curStill.n }, `${sh.id}: still approved`) }) : null,
      !ui.makeStill ? btn(stills.length ? "Make another still" : "Make the still", { main: !curStill, icon: "plus", disabled: !st.ready, onclick: () => openStill(ctx, sh) }) : null,
      !ui.makeStill ? changeWords(ctx, sh, "still", true) : null,
      !ui.makeStill ? btn(sh.blocking ? "Blocking: on" : "Blocking", { quiet: true, disabled: !st.ready, title: "Show the engine where each character and thing is in the frame, and how big", onclick: () => openBlocking(ctx, sh) }) : null,
      file, btn("Add your own", { icon: "bringin", onclick: () => file.click() })),
    stillPanel(ctx, sh));

  const starts = (d.states.starts || {})[sh.id];
  const canClip = clipOpens(st, sh, takes.length, starts) || !sh.still?.approved;
  // What the clip is made from: a setting of the shot. Not offered while the shot carries on from the clip before (that wins).
  const carries = (sh.join || "cut") !== "cut" && !!before;
  const openPrev = !!(d.project.settings || {}).open_prev;
  const prevBox = h("input", { type: "checkbox", checked: openPrev, "aria-label": OPEN_PREV_LABEL, onchange: async (ev) => {
    try { await post("/ads/api/project/open_prev", { name: S.name, on: ev.target.checked }); const open = !!ui.makeClip; await reload(); toast(ev.target.checked ? "Every shot after the first now opens on the last frame of the one before, unless it chose otherwise" : "Shots that followed this setting start from the still again. Shots that chose a start keep it."); if (open) openClip(ctx, sh); }
    catch (e) { toast(e.message, "bad"); }
  } });
  const fromPart = carries ? null : h("div", { style: { marginTop: "12px" } }, field("The clip starts", select(null, clipFromChoices(before), startsFrom(sh, starts), async (v) => {
    try { await post("/ads/api/shot/clip_from", { name: S.name, id: sh.id, clip_from: v }); const open = !!ui.makeClip; await reload(); toast(v === "references" ? `${sh.id}: the clip is made from reference pictures` : v === "still_refs" ? `${sh.id}: the clip is made from reference pictures, opening on the still` : v === "prev_refs" ? PREV_TOAST(sh.id, before) : `${sh.id}: the clip is made from the still`); if (open) openClip(ctx, sh); }
    catch (e) { toast(e.message, "bad"); }
  }, "What the clip is made from"), before ? CLIP_FROM_HELP + " " + PREV_HELP : CLIP_FROM_HELP),
    h("label", { cls: "ads-tick", style: { marginTop: "8px" } }, prevBox, h("span", { cls: "t-body" }, OPEN_PREV_LABEL, h("span", { cls: "t-meta", style: { display: "block" } }, OPEN_PREV_HELP))));
  const clipSec = sec("Clip",
    curTake ? [player(ctx, curTake, false),
      takes.length > 1 ? h("div", { cls: "ads-versions", role: "group", "aria-label": "Takes" }, takes.map((t) => h("button", { type: "button", cls: "ver take", "aria-pressed": String(t.n === curTake.n),
        "aria-label": `Take ${t.n}${t.n === sh.kept ? ", kept" : t.status === "rejected" ? ", rejected" : ""}`, onclick: () => { ui.take = t.n; ctx.renderInspector(false); } },
        h("span", { cls: "t-meta t-mono" }, "t" + t.n + (laidOn(t)?.tag || "")), t.n === sh.kept ? h("span", { cls: "tick" }, icon("check", 12)) : null))) : null,
      // a take drawn on a copy: rain word for word as before, and one with only provenance.post (Weather and light) by its own words
      laidOn(curTake) ? h("p", { cls: "t-meta", "data-part": laidOn(curTake).kind, style: { marginTop: "8px" } }, laidOn(curTake).line) : null,
      // who was cut out, and who was not and why, from the take's own record: never from a card or a job
      curTake.provenance?.rain ? h("ul", { cls: "ads-list", "data-part": "rain-cutout", style: { marginTop: "8px" } }, cutoutLines(curTake.provenance.rain.vision, curTake.n).map((r) => h("li", { style: r.warn ? { color: "var(--warn)" } : null }, icon(r.warn ? "alert" : "dot", 16), h("span", {}, r.text)))) : null,
      h("p", { cls: "t-meta", style: { marginTop: "8px" } }, [`Take ${curTake.n}`, curTake.n === sh.kept ? "kept" : curTake.status === "rejected" ? (reasonWord(curTake.reject_reason) ? `rejected for ${reasonWord(curTake.reject_reason)}` : "rejected") : "not kept yet",
        curTake.provenance?.quality ? ({ ltx25: "LTX-2.5 · Preview", ltx25_hd: "LTX-2.5 · Final", pih3_1080: "pi-H3 · 1080p", final: "final quality", preview: "preview quality", preview_x2: "preview, enlarged 2x", two_stage: "final size, two stages", pih3: "pi-H3, 4 steps", pih3_fast: "pi-H3, 2 steps" }[curTake.provenance.quality] || curTake.provenance.quality) : null, curTake.provenance?.clip_seconds ? `${curTake.provenance.clip_seconds} s` : null,
        curTake.seed != null ? `seed ${curTake.seed}` : null, curTake.latent ? "latent saved" : null].filter(Boolean).join(" · ")),
      cl.reasons.length ? h("div", { style: { marginTop: "8px" } }, h("p", { cls: "t-meta" }, "Needs redoing because"), list(cl.reasons, "alert")) : null,
      // said, and no reason to make the clip again (links.clip_state: a sheet approved after a clip made from the same picture)
      (cl.advice || []).map((a) => h("p", { cls: "t-meta", style: { marginTop: "8px" } }, a[0].toUpperCase() + a.slice(1) + ".")),
      h("div", { style: { display: "flex", gap: "8px", marginTop: "12px", flexWrap: "wrap" } },
        !renderOnly(curTake) && curTake.n !== sh.kept ? btn("Keep this take", { main: true, icon: "check", onclick: () => act("/ads/api/shot/take", { n: curTake.n, action: "keep" }, `${sh.id}: take ${curTake.n} kept`) }) : null,
        curTake.status !== "rejected" ? btn("Reject", { onclick: () => act("/ads/api/shot/take", { n: curTake.n, action: "reject" }, `${sh.id}: take ${curTake.n} rejected`) }) : null,
        btn("Review", { icon: "play", title: "Review this shot's takes large (R)", onclick: () => ctx.review(sh.id) }),
        isVideo(curTake.file) ? markButton(ctx,"clip",sh.id,curTake,n=>{ui.take=n;}) : null,
        isVideo(curTake.file) ? btn("Weather and light", { icon: "rain", title: "Change the time of day, light lamps, add haze or rain, on a copy of this take. It lands as a new draft take; this take is not changed.", onclick: () => openRain(ctx, sh, curTake.n) }) : null,
        deleteButton("Delete this take", () => ctx.openDelete("take", { id: sh.id, n: curTake.n }, () => { ui.take = null; }), `Move take ${curTake.n} to the bin`))]
      : h("p", { cls: "t-body dim" }, canClip ? "No clip yet." : "The clip is made from the approved still."),
    fromPart,
    !curTake && cl.reasons.length ? list(cl.reasons, "alert") : null,
    cl.rejected ? h("p", { cls: "t-meta", style: { marginTop: "8px" } }, cl.rejected === 1 ? "The one take of this shot was rejected. Make another take." : `All ${cl.rejected} takes of this shot were rejected. Make another take.`) : null,
    canClip && !ui.makeClip ? h("div", { style: { marginTop: "12px", display: "flex", gap: "8px", flexWrap: "wrap" } }, btn(takes.length ? "Make another take" : "Make the clip", { main: !curTake, icon: "plus", onclick: () => openClip(ctx, sh) }),
      changeWords(ctx, sh, "clip", true)) : null,
    clipPanel(ctx, sh));

  // Which version: when something this shot uses is in a folder, the shot can use any member of it.
  // one or the other: the whole scene, or from this shot on (the server refuses both)
  const whole = h("input", { type: "checkbox", "aria-label": "For the whole scene", onchange: () => { if (whole.checked) onward.checked = false; } });
  const onward = h("input", { type: "checkbox", "aria-label": "From this shot on", onchange: () => { if (onward.checked) whole.checked = false; } });
  const choices = (sh.uses || []).filter((u) => d.project.library[u.item] && members(d, u.item).length > 1);
  const whichSec = choices.length ? sec("Which version", choices.map((u) => field(d.project.library[u.item].name,
      select(null, members(d, u.item).map((id) => [id, d.names[id]]), u.item, async (v) => {
        try { const r = await post("/ads/api/shot/which", { name: S.name, id: sh.id, old: u.item, new: v, scene: whole.checked, onward: onward.checked }); await reload(); toast(r.shots.length ? `${d.names[v]} is used in ${r.shots.join(", ")}` : "Nothing changed"); }
        catch (e) { toast(e.message, "bad"); }
      }, `Which version of ${d.project.library[u.item].name}`))),
    h("label", { cls: "ads-tick", style: { marginTop: "8px" } }, whole, h("span", { cls: "t-body" }, "For the whole scene", h("span", { cls: "t-meta", style: { display: "block" } }, "A still or clip made with the other version is then marked for redoing."))),
    h("label", { cls: "ads-tick", style: { marginTop: "8px" } }, onward, h("span", { cls: "t-body" }, "From this shot on", h("span", { cls: "t-meta", style: { display: "block" } }, "This shot and the later shots of the scene, up to one where the earlier state ends (Edit the shot).")))) : null;
  const place = (sh.uses || []).find(u => u.role === "place");
  const set = place && setButton(ctx, d.project.library[place.item], sh);
  return [head, set && sec(null, set), whichSec, stillSec, clipSec, ...info].filter(Boolean);
}

// ---------------------------------------------------------------- review mode: one take large, keys to decide
// The take is shown beside the still it was made from, with a strip of its frames under it and what was measured on it
// (ads/takecheck.py: the first frame against the still, where each cut landed, sharpness, sound). The notes are asked
// for when a take is looked at and painted in place when they come, so the clip that is playing is not drawn again.
// They advise: K and X decide, one key each, and a reason for a reject is offered afterwards, never asked for first.
const checks = new Map();  // what was measured, by take (checkKey): shown at once when the take is looked at again
const asking = new Map();  // the requests on their way, by take: one take is asked about by one request at a time
function takeNotes(ctx, sid, cur) {
  const { S, get } = ctx, key = checkKey(S.name, sid, cur);
  const lines = h("div", { cls: "lines", "aria-live": "polite" }), frames = h("div", { cls: "frames" });
  const paint = (c) => {
    const n = warnings(c);
    lines.replaceChildren(h("p", { cls: "t-meta" }, !c.measured ? "Measured on this take" : n ? `Measured on this take: ${n} to look at` : "Measured on this take: nothing stands out"),
      h("ul", { cls: "ads-list" }, (c.lines || []).map((l) => h("li", { "data-level": l.level }, icon(LEVEL_ICON[l.level] || "dot", 16), h("span", {}, l.text)))));
    const lay = stripLayout(c.strip);
    frames.replaceChildren(...(lay ? [h("img", { src: "/ads/api/shot/take_strip?" + new URLSearchParams({ name: S.name, file: c.strip.file }), alt: `Frames of take ${cur.n}: ${lay.cells.map((x) => x.label.toLowerCase()).join(", ")}`, loading: "lazy",
        style: { aspectRatio: `${lay.width} / ${lay.tall}` } }),  // the strip's shape is known before it loads, so the notes under it do not jump
      h("div", { cls: "cells" }, lay.cells.map((x) => h("span", { cls: "t-meta", title: x.frame != null ? `Frame ${x.frame}` : null }, x.label)))] : []));
    frames.style.width = lay ? `${lay.width}px` : "";
  };
  const had = checks.get(key);
  if (had) paint(had.check); else lines.replaceChildren(h("p", { cls: "t-meta" }, "Measuring this take"));
  // whichever look asked, the answer is painted here too when it comes; no answer at all leaves what was measured before
  const show = (answer) => answer.then((c) => { if (lines.isConnected) paint(c); },
    () => { if (!checks.has(key) && lines.isConnected) lines.replaceChildren(h("p", { cls: "t-meta" }, "This take could not be measured just now.")); });
  if (asking.has(key)) show(asking.get(key));  // a request for this take is on its way: a second one is not sent (the page is drawn again while it waits)
  else if (askAgain(had, S.data)) {  // not measured yet, or the film was read again since (a shot was edited, a take decided)
    const data = S.data;
    const answer = get("/ads/api/shot/take_check?" + new URLSearchParams({ name: S.name, id: sid, n: cur.n }))
      .then((r) => { if (keepsCheck(r.check)) checks.set(key, { check: r.check, data }); else checks.delete(key); return r.check; })  // "could not be measured" is shown, not kept: the next look asks again
      .finally(() => asking.delete(key));
    asking.set(key, answer);
    show(answer);
  }
  return { lines, frames };
}

// Pin a frame: the frame the player stands on, of a kept take, becomes a draft version of whom you choose (ads/pin.py).
// The player is paused so the frame does not move while the dialog is open. Nothing is approved or replaced.
async function openPin(ctx, sid, take) {
  const { S, get, post, reload, toast, dialog } = ctx;
  const v = S.root.querySelector("video.ads-player");
  if (v) v.pause();
  const frame = pinFrame(v ? v.currentTime : 0, takeFrames(take));
  let plan;
  try { plan = await get("/ads/api/shot/pin_plan?" + new URLSearchParams({ name: S.name, id: sid })); } catch (e) { toast(e.message, "bad"); return; }
  const choices = pinChoices(plan.targets);
  if (!choices.length) { toast("The Library has no person, place or thing to pin a frame to.", "bad"); return; }
  let item = choices[0][0];
  const go = btn("Pin as a draft", { main: true, onclick: async () => {
    go.disabled = true;
    try {
      const r = await post("/ads/api/shot/pin_frame", { name: S.name, id: sid, n: take.n, at: frame / 24, item });
      d.remove(); await reload(); toast(`${S.data.names[item] || item}: version ${r.version.n} added as a draft, from ${sid} take ${take.n}`);
    } catch (e) { go.disabled = false; toast(e.message, "bad"); }
  } });
  const d = dialog("Pin this frame", h("div", { style: { display: "grid", gap: "12px" } },
    h("p", { cls: "t-body" }, pinWhat(sid, take.n, frame)),
    field("Add it as a version of", select(null, choices, item, (x) => { item = x; }, "Whom to pin the frame to")),
    h("p", { cls: "t-meta" }, "It arrives as a draft, marked as from a take. A frame of a clip is softer and smaller than a picture made here: it suits a pose or a moment (someone kneeling, sitting), not fine detail. Nothing is replaced.")),
    [btn("Cancel", { quiet: true, onclick: () => d.remove() }), go]);
}

import { compareTakes } from "./compare.js";

export function reviewView(ctx) {
  const { S, post, reload, toast, media } = ctx, p = S.data.project;
  const order = p.scenes.flatMap((sc) => sc.shots).filter((sid) => (p.shots[sid].takes || []).length);
  const sid = order.includes(S.review) ? S.review : order[0];
  if (!sid) return h("div", { cls: "ads-page is-in" }, h("div", { cls: "ads-empty" }, h("h2", { cls: "t-title" }, "Nothing to review yet"), h("p", { cls: "t-body" }, "Takes appear here when a clip has been made."),
    btn("Back to the Board", { main: true, onclick: () => ctx.review(null) })));
  S.review = sid;
  if (S.repairReview?.id === sid) ui.take = S.repairReview.n;
  S.repairReview = null;
  const sh = p.shots[sid], takes = sh.takes.slice().sort((a, b) => a.n - b.n);
  const cur = takes.find((t) => t.n === ui.take) || takes.find((t) => t.n === sh.kept) || takes[takes.length - 1];
  ui.shot = sid; ui.take = cur.n;
  const decide = async (action) => { try { await post("/ads/api/shot/take", { name: S.name, id: sid, n: cur.n, action }); await reload(); toast(`${sid}: take ${cur.n} ${action === "keep" ? "kept" : "rejected"}`); if (action === "keep") move(1); } catch (e) { toast(e.message, "bad"); } };
  const move = (step) => { const i = order.indexOf(sid) + step; if (order[i]) { S.review = order[i]; ui.take = null; ctx.renderWork(); } };
  const pick = (step) => { const i = takes.indexOf(cur) + step; if (takes[i]) { ui.take = takes[i].n; ctx.renderWork(); } };
  // why a rejected take was rejected: one press on a word, after the reject. The same word again takes it away.
  // The reason is posted and painted where it stands: the page is not read and drawn again for it, so the take that is
  // playing goes on playing. The take in hand is given the word the server kept, as the next read of the film would.
  const because = async (r) => {
    try {
      const j = await post("/ads/api/shot/take", { name: S.name, id: sid, n: cur.n, action: "reject", reason: r });
      const kept = j.take && typeof j.take === "object" ? j.take.reject_reason : r;
      if (kept) cur.reject_reason = kept; else delete cur.reject_reason;
      paintWhy();
    } catch (e) { toast(e.message, "bad"); }
  };
  const still = stillOf(sh, cur), notes = takeNotes(ctx, sid, cur);
  const said = () => (cur.n === sh.kept ? "kept" : cur.status === "rejected" ? (reasonWord(cur.reject_reason) ? `rejected for ${reasonWord(cur.reject_reason)}` : "rejected") : "not kept yet");
  const metaWord = () => `Take ${cur.n} of ${takes.length} · ${said()}${cur.seed != null ? ` · seed ${cur.seed}` : ""} · shot ${order.indexOf(sid) + 1} of ${order.length} with takes`;
  const meta = h("p", { cls: "t-meta" }, metaWord());
  const whyHead = h("p", { cls: "t-meta" }), whyChips = REASONS.map(([id, label]) => h("button", { cls: "ads-chip", type: "button", "data-reason": id, onclick: () => because(cur.reject_reason === id ? "" : id) }, label));
  const paintWhy = () => {
    whyHead.textContent = cur.reject_reason ? "Rejected for" : "Rejected. Why, if you want to say";
    for (const b of whyChips) b.setAttribute("aria-pressed", String(cur.reject_reason === b.getAttribute("data-reason")));
    meta.textContent = metaWord();
  };
  paintWhy();
  ctx.reviewKeys({ k: () => !renderOnly(cur)&&decide("keep"), x: () => decide("reject"), arrowright: () => pick(1), arrowleft: () => pick(-1), arrowdown: () => move(1), arrowup: () => move(-1),
    " ": () => { const v = S.root.querySelector("video.ads-player"); if (v) (v.paused ? v.play() : v.pause()); } });
  return h("div", { cls: "ads-review", "aria-label": "Review takes" },
    h("div", { cls: "bar" }, h("div", { cls: "grow" }, h("h1", { cls: "t-section" }, `${sid} · ${sh.title || sh.action || ""}`),
      meta),
      takes.length > 1 ? btn("Compare", { onclick: () => compareTakes(ctx, sh, cur) }) : null,
      btn("Keep (K)", { main: cur.n !== sh.kept, disabled: renderOnly(cur)||cur.n === sh.kept, onclick: () => decide("keep") }), btn("Reject (X)", { disabled: cur.status === "rejected", onclick: () => decide("reject") }),
      canPin(sh, cur) ? btn("Pin this frame", { title: "The frame the player stands on becomes a draft version of a person, place or thing", onclick: () => openPin(ctx, sid, cur) }) : null,
      btn("", { quiet: true, icon: "x", title: "Leave review (Esc)", onclick: () => ctx.review(null) })),
    h("div", { cls: "stage" },
      h("div", { cls: "beside" }, still ? [h("img", { src: media(still.file, 960), alt: `Still ${still.n} of ${sid}`, cls: "ads-player big", decoding: "async" }),
        h("p", { cls: "t-meta" }, still.made ? `The still this take was made from (version ${still.n})` : `The shot's approved still (version ${still.n})`)]
        : [h("span", {}), h("p", { cls: "t-meta" }, cur.carry ? `This take carries on from ${cur.carry.from}'s clip, so it has no still.` : "This shot has no still to show beside the take.")]),
      h("div", { cls: "take" }, player(ctx, cur, true), notes.frames),
      h("div", { cls: "notes ads-scroll" },
        cur.status === "rejected" ? h("div", { cls: "why", role: "group", "aria-label": "Why this take was rejected" },
          whyHead, h("div", { cls: "chips" }, whyChips),
          h("p", { cls: "t-meta dimmer" }, "The next run card for this shot's clip says it.")) : null,
        notes.lines,
        h("p", { cls: "t-meta dimmer" }, "These notes advise. Only Keep and Reject decide."),
        craftFolds(ctx, sid))),
    h("div", { cls: "strip", role: "group", "aria-label": "Takes of this shot" }, takes.map((t) => h("button", { cls: "ads-chip", type: "button", "aria-pressed": String(t.n === cur.n),
      onclick: () => { ui.take = t.n; ctx.renderWork(); } }, `Take ${t.n}${t.n === sh.kept ? ", kept" : t.status === "rejected" ? ", rejected" : ""}`)),
      h("span", { cls: "t-meta", style: { marginLeft: "auto" } }, "K keep · X reject · arrows: left and right change take, up and down change shot · Space plays")));
}
