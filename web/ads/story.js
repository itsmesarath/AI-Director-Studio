// AI Director Studio: the Story workspace. The script on the left, the scenes and shots it becomes on the right.
// "Plan shots" plans by rules on the server (no AI). "Plan with AI" asks the model chosen in Settings, after a cost card.
// Either way the plan is shown first, and only "Use this plan" saves. A plan the AI was paid to write is kept by the
// server in the project's folder: it is offered here until it is used or thrown away.
import { h, icon, btn, empty, field, seconds, keepPlace } from "./ui.js";
import { planWithAI, directAll } from "./auto.js";
import { sequenceView } from "./film_direction.js";
import { directLabel, heldNotice, droppedWord, tickedPeople, guessLabel } from "./auto_logic.js";
import { usedLine } from "./settings_logic.js";
import { flagIcon } from "./craft_logic.js";
import { sceneNotesPart } from "./why.js";
import { purposeLine, replacesWord } from "./why_logic.js";
import { sizeTick, sheetsTick } from "./picsize.js";
import { chosenRows, styleChoices, styleLine, lookChoice, lookAfterChoice, prompterNote, STYLE_HELP } from "./words_logic.js";

// Keep the working copy separate from the accepted plan. A recreated film can reuse a name.
const draftKey = (S) => JSON.stringify(["ads.script.v1", S.name, S.data.project.created]);
const unsaved = new Map();
function readDraft(key) {
  if (unsaved.has(key)) return unsaved.get(key);
  try { return localStorage.getItem(key); } catch { return null; }
}
function writeDraft(key, value) {
  try {
    if (value == null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
    unsaved.delete(key);
  } catch { unsaved.set(key, value); }
}
const boxText = (S) => readDraft(draftKey(S)) ?? S.data.script ?? "";

// Story and the Command Center edit the same working copy. A plan still needs
// an explicit review before it replaces any accepted script.
export function scriptDraft(S,value){
  const key=draftKey(S);
  if(value!==undefined)writeDraft(key,value===(S.data.script||"")?null:value);
  return {text:boxText(S),temporary:unsaved.has(key)};
}

export async function planScript(ctx,text,ai=true){
  const {S}=ctx, name=S.name, visit=S.visit;
  if(!text.trim()||S.data.story_blocked||S.data.planning||S.data.plan_waiting)return;
  if(ai)return planWithAI(ctx,text,{show:(plan,script,info)=>planDialog(ctx,plan,script,info),held:()=>openHeld(ctx)});
  try{
    const {plan}=await ctx.post("/ads/api/story/propose",{name,text});
    if(S.name===name&&S.visit===visit)planDialog(ctx,plan,text);
  }catch(e){if(S.name===name&&S.visit===visit)ctx.toast(e.message,"bad");}
}

// The plan, shown before anything is saved. Only Use this plan saves.
//   by rules (no `ai`): a name in capitals that the reader only guessed is a person gets a tick box. A tick asks for
//     the plan again (a read), and the same ticks go with Use this plan, so the plan saved is the plan shown.
//   by the AI (ai = {token, used, words}): the plan was paid for. The server keeps it in the project until it is used
//     or thrown away, so closing this loses nothing; a press beside the dialog does not close it.
function planDialog(ctx, first, text, ai) {
  const { S, post, reload, toast, dialog } = ctx;
  const key = draftKey(S);
  let plan = first, busy = false;
  const ticks = {};  // name -> ticked, where it was changed here
  const people = () => tickedPeople(plan.guessed_people, ticks);
  const why = h("span", { cls: "ads-why grow" });
  const say = (t, bad) => { why.textContent = t || ""; why.style.color = bad ? "var(--warn)" : ""; };
  const row = (a, b) => [h("span", { cls: "t-meta" }, a), h("span", {}, b)];
  const body = h("div", { style: { display: "grid", gap: "16px" } });
  const use = btn("Use this plan", { main: true, onclick: async () => {
    if (busy) return;
    busy = true; use.disabled = true;
    try {
      await post(ai ? "/ads/api/story/apply_ai" : "/ads/api/story/apply", ai ? { name: S.name, token: ai.token } : { name: S.name, text, people: people() });
      const t = plan.totals;
      // An AI plan may have been written for an older script. Keep subsequent typing.
      if (readDraft(key) === text) writeDraft(key, null);
      d.remove(); S.sel = null; await reload();
      toast(`Planned ${t.shots} shot${t.shots === 1 ? "" : "s"} in ${t.scenes} scene${t.scenes === 1 ? "" : "s"}`, null, ai ? ["Direct every shot", () => directAll(ctx)] : null);
    } catch (e) { say(e.message, true); busy = false; use.disabled = !!plan.blocked; }
  } });
  const again = async (name, on) => {  // a tick changed: the plan is read again with the ticked names. Nothing is saved.
    ticks[name] = on;
    try { plan = (await post("/ads/api/story/propose", { name: S.name, text, people: people() })).plan; if (d.isConnected) draw(); }
    catch (e) { say(e.message, true); }
  };
  function draw() {
    const t = plan.totals, guessed = ai ? [] : (plan.guessed_people || []);
    use.disabled = busy || !!plan.blocked;
    say(plan.blocked || (plan.replaces.shots ? replacesWord(plan.replaces) : ai ? "The plan is kept until you use it or throw it away." : ""), !!plan.blocked);
    keepPlace(body, [""], () => body.replaceChildren(...[
      ai && ai.words ? h("p", { cls: "t-body" }, ai.words) : null,
      h("div", { cls: "ads-kv" }, row("Scenes", String(t.scenes)), row("Shots", `${t.shots}, with ${t.cuts} cuts`), row("Length", seconds(t.seconds)), row("Spoken lines", String(t.lines)),
        row("New in the Library", plan.items_new.length ? plan.items_new.map((i) => (i.label ? `${i.name} (${i.label})` : i.name)).join(" · ") : "Nothing new"),
        ai ? row("Planned by", [plan.by, usedLine(ai.used)].filter(Boolean).join(". ")) : null, ai && plan.look ? row("The look", plan.look) : null),
      sequenceView((plan.scenes || []).flatMap(sc => sc.shots)),
      guessed.length ? h("div", { style: { display: "grid", gap: "8px" }, role: "group", "aria-label": "Names in capitals: which are people" },
        h("p", { cls: "t-meta" }, "Names in capitals in the action. Tick the ones that are people"),
        guessed.map((g) => h("label", { cls: "ads-tick" }, h("input", { type: "checkbox", checked: g.name in ticks ? ticks[g.name] : g.person, "aria-label": `${g.name} is a person`, onchange: (e) => again(g.name, e.target.checked) }),
          h("span", { cls: "t-body" }, guessLabel(g)))),
        h("p", { cls: "t-meta dimmer" }, "A ticked name becomes a person in the Library and in the shots that name it. An unticked one stays a word in the action.")) : null,
      // what the planner chose that the script does not say: seen here before Use this plan, which is where it is accepted
      chosenRows(plan.chosen).length ? h("div", { style: { display: "grid", gap: "8px" }, role: "group", "aria-label": "Chosen by the planner, not in your script" },
        h("p", { cls: "t-meta" }, "Chosen by the planner, not in your script"),
        h("div", { cls: "ads-kv" }, chosenRows(plan.chosen).map(([n, t]) => row(n, t)))) : null,
      plan.notes.length ? h("ul", { cls: "ads-list" }, plan.notes.map((n) => h("li", {}, icon("alert", 16), h("span", {}, n)))) : null,
      h("p", { cls: "t-meta" }, ai ? "Planned by the AI and held to the Studio's limits: up to three cuts and twelve seconds a shot, one speaker per shot, time to hear every line. Anything the app had to correct is listed above. Every shot, description and prompt can be edited after."
        : "Made by rules, with no AI: one action or one spoken line per cut, one speaker per shot, up to three cuts and twelve seconds a shot.")].filter(Boolean)));
  }
  const d = dialog("The plan for this script", body, [why, btn(ai ? "Not now" : "Cancel", { quiet: true, title: ai ? "Close this. The plan stays on the Story page until you use it or throw it away." : null, onclick: () => d.remove() }), use], { stay: !!ai });
  draw();
  return d;
}

// A plan the AI was paid to write is waiting in the project: read it again and show it. Reads only; nothing is paid.
export async function openHeld(ctx) {
  const { S, post, reload, toast, dialog } = ctx;
  let held;
  try { held = (await post("/ads/api/story/held_plan", { name: S.name, text: boxText(S) })).held; } catch (e) { toast(e.message, "bad"); return; }
  if (!held) { toast("No plan is waiting any more."); await reload(); return; }
  if (!held.plan) {  // the answer is kept, but it cannot be turned into a plan for the film as it is now
    const d = dialog("The plan that is waiting", h("div", { style: { display: "grid", gap: "8px" } }, h("p", { cls: "t-body" }, held.words),
      h("p", { cls: "t-body", style: { color: "var(--warn)" } }, held.problem || "This plan cannot be shown.")),
    [btn("Close", { onclick: () => d.remove() }), btn("Throw it away", { onclick: () => { d.remove(); throwAway(ctx, held); } })]);
    return;
  }
  planDialog(ctx, held.plan, held.script, { token: held.token, used: held.ai, words: held.words });
}

// Throw the waiting plan away, after one question. The AI's answer is moved aside in the project's folder, not deleted.
function throwAway(ctx, w) {
  const { S, post, reload, toast, dialog } = ctx;
  const why = h("span", { cls: "ads-why grow" });
  const d = dialog("Throw this plan away?", h("div", { style: { display: "grid", gap: "8px" } }, h("p", { cls: "t-body" }, w.words),
    h("p", { cls: "t-body" }, "The Studio stops offering it. The AI's answer is not deleted: it is moved into the project's ai_plans folder."),
    h("p", { cls: "t-meta" }, "Planning again with the AI is a new paid request.")),
  [why, btn("Keep it", { onclick: () => d.remove() }), btn("Throw it away", { main: true, onclick: async () => {
    try { const r = await post("/ads/api/story/drop_plan", { name: S.name, token: w.token }); d.remove(); await reload(); toast(droppedWord(r.dropped)); }
    catch (e) { why.textContent = e.message; why.style.color = "var(--warn)"; }
  } })]);
}

// The film's look, and the words for each place and each light. They go into every picture and clip made from now on.
const nice = (k) => { const t = String(k || "").replace(/_/g, " ").toLowerCase(); return t ? t[0].toUpperCase() + t.slice(1) : ""; };
// Story > Look and places, opened from elsewhere (the Prompter drawer points here: the film's look is chosen only here).
export function openLook(ctx) { if (ctx.S.data) wordsDialog(ctx); }
function wordsDialog(ctx) {
  const { S, get, post, reload, dialog, toast } = ctx, p = S.data.project, t = p.text || {}, set = p.settings || {};
  const uniq = (k) => [...new Set(p.scenes.map((sc) => sc[k]).filter(Boolean))];
  const places = uniq("place"), lights = uniq("light");
  const look = h("textarea", { rows: 3, maxlength: 900, "aria-label": "The look of the film" }, t.style || "");
  const pl = places.map((k) => [k, h("textarea", { rows: 4, maxlength: 900, "aria-label": `The place ${nice(k)}` }, (t.places || {})[k] || "")]);
  const li = lights.map((k) => [k, h("textarea", { rows: 2, maxlength: 900, "aria-label": `The light ${nice(k)}` }, (t.lights || {})[k] || "")]);
  const why = h("span", { cls: "ads-why grow" }, "Used in pictures and clips made from now on. What is already made stays as it is.");
  // Choose a style: the select fills the look box with the style's look words (yours to edit); Save sends the choice
  const pick = { style: set.style || "", variant: "", styles: [] };
  const own = look.value;  // the film's own words, put back when "No style chosen" is chosen again
  const about = h("span", { cls: "t-meta dimmer", id: "ads-style-about", "aria-live": "polite" }, STYLE_HELP);
  const styleSel = h("select", { "aria-label": "Choose a style for the film", "aria-describedby": "ads-style-about", disabled: true, onchange: (e) => choose(e.target.value) }, h("option", { value: "" }, "Loading the styles..."));
  const showStyle = () => {
    const st = pick.styles.find((x) => x.slug === pick.style);
    about.textContent = [styleLine(st), STYLE_HELP, prompterNote(set, pick.styles)].filter(Boolean).join(" ");
  };
  const choose = (slug) => {
    const st = pick.styles.find((x) => x.slug === slug), prev = pick.styles.find((x) => x.slug === pick.style);
    look.value = lookAfterChoice(look.value, own, prev, st);
    pick.style = slug;
    showStyle();
  };
  get("/ads/api/prompter/styles").then((lib) => {
    pick.styles = lib.styles || [];
    styleSel.replaceChildren(...styleChoices(pick.styles).map(([v, n]) => h("option", { value: v, selected: v === pick.style }, n)));
    styleSel.disabled = false; showStyle();
  }).catch((e) => { styleSel.replaceChildren(h("option", { value: "" }, "The styles could not be read")); about.textContent = e.message; });
  // a tick changes a setting at once, and the page is not reloaded while words are being typed: it is when the dialog
  // goes, however it goes (Cancel, a click beside it), so the Next button and the run list say what the setting asks
  let ticked = false;
  const told = (err, said) => { why.textContent = err ? err.message : said; if (!err) ticked = true; };
  const d = dialog("The look, the places and the light", h("div", { cls: "ads-words ads-scroll" },
    h("label", { cls: "ads-field" }, h("span", { cls: "t-meta" }, "Choose a style"), h("span", { cls: "ads-select" }, styleSel, icon("down", 14)), about),
    field("The look of the film", look, "One sentence on the drawing style. It goes into every picture and every clip, word for word. Describe the drawing, not who is in it: words such as figures or characters here can add people to an empty place."),
    pl.map(([k, el]) => field(`Place: ${nice(k)}`, el, "What is there and where it is: left, right, the ground, what things are made of. Leave people out.")),
    li.map(([k, el]) => field(`Light: ${nice(k)}`, el, "The light and the weather at this time of day.")),
    sizeTick(ctx, told, true),
    sheetsTick(ctx, told, true)),
  [why, btn("Cancel", { quiet: true, onclick: () => d.remove() }), btn("Save the words", { main: true, onclick: async () => {
    try {
      const r = await post("/ads/api/project/words", { name: S.name, ...lookChoice(pick.style, pick.variant, set), style: look.value, places: Object.fromEntries(pl.map(([k, el]) => [k, el.value])), lights: Object.fromEntries(li.map(([k, el]) => [k, el.value])) });
      ticked = false; d.remove(); await reload(); toast(["The look, the places and the light are saved.", (r && r.chose && r.chose.note) || ""].filter(Boolean).join(" "));
    } catch (e) { why.textContent = e.message; }
  } })]);
  const gone = new MutationObserver(() => { if (!d.isConnected) { gone.disconnect(); if (ticked) reload(); } });
  if (d.parentNode) gone.observe(d.parentNode, { childList: true });
}

export function storyView(ctx, animate) {
  const { S, post, toast } = ctx;
  const d = S.data, p = d.project;
  const key = draftKey(S), text = boxText(S);
  const status = h("span", { cls: "t-meta", role: "status" });
  const reset = btn("Discard draft", { quiet: true, onclick: () => {
    const confirm = ctx.dialog("Discard this script draft?", h("p", {}, "The last accepted script will replace this draft."),
      [btn("Cancel", { onclick: () => confirm.remove() }), btn("Discard", { onclick: () => {
        confirm.remove(); box.value = d.script || ""; box.dispatchEvent(new Event("input")); box.focus();
      } })]);
  } });
  function showDraft() {
    const dirty = box.value !== (d.script || "");
    status.textContent = unsaved.has(key) ? "Browser storage unavailable. Changes last only until reload."
      : dirty ? "Draft saved in this browser" : "";
    reset.hidden = !dirty;
  }
  const note = heldNotice(d.plan_waiting, d.planning);  // a paid plan is waiting, or one is being written
  const busyAI = !!note;  // one paid plan at a time: use the one that waits, or throw it away, before paying for another
  const box = h("textarea", { cls: "ads-script ads-scroll", spellcheck: "false", "aria-label": "Script",
    placeholder: "EXT. FOREST PATH - NIGHT\n\nRain falls through the canopy. Kesari pushes through the wet leaves.\n\nKESARI\n(quietly)\nSomeone is still awake." }, text);
  const why = h("span", { cls: "ads-why" }, d.story_blocked || "");
  const go = btn("Plan shots", { title: "Quick breakdown from screenplay headings. For prose or a full Library, use Plan with AI.", disabled: busyAI || !text.trim() || !!d.story_blocked, onclick: async () => {
    await planScript(ctx,box.value,false);
  } });
  const cloud = d.cloud;
  const withAI = btn(cloud ? `Plan with ${cloud.name}` : d.local_model ? "Plan locally" : "Plan with AI", { main: !!cloud || !!d.local_model, disabled: !text.trim() || !!d.story_blocked || busyAI,
    title: d.planning ? "The AI is planning this film now. Its plan is shown here when it arrives." : d.plan_waiting ? "Review the waiting plan before creating another."
      : cloud ? "The model chosen in Settings plans the film with your director skill. A cost card comes first." : d.local_model ? "Plan on this computer with "+d.local_model : "Choose an AI in Settings first",
    onclick: () => planScript(ctx,box.value) });
  showDraft();
  box.addEventListener("input", () => {
    writeDraft(key, box.value === (d.script || "") ? null : box.value);
    showDraft(); go.disabled = withAI.disabled = busyAI || !box.value.trim() || !!d.story_blocked; });
  // A plan that was paid for is never out of sight: it is offered here until it is used or thrown away.
  const waiting = note ? h("section", { cls: "ads-prov", role: "status", "aria-label": "A plan by the AI" }, h("p", { cls: "t-body" }, note.text),
    note.look ? h("div", { cls: "ads-prow" }, btn("Look at the plan", { main: true, title: "Show the plan again. Nothing is paid for again, and nothing is saved until you press Use this plan.", onclick: () => openHeld(ctx) }),
      btn("Throw it away", { quiet: true, title: "Stop offering this plan. The AI's answer is moved aside in the project's folder, not deleted.", onclick: () => throwAway(ctx, d.plan_waiting) })) : null) : null;
  const left = h("section", { cls: "ads-story-script" + (waiting ? " has-note" : ""), "aria-label": "Script" },
    h("div", { cls: "ads-pagehead", style: { marginBottom: "12px" } }, h("div", { cls: "grow" }, h("h2", { cls: "t-section" }, "Script"),
      h("p", { cls: "t-meta" }, "A heading such as EXT. FOREST - NIGHT starts a scene. A name alone in capitals speaks the lines under it.")), h("div", { cls: "ads-prow" }, withAI, go)),
    waiting, h("div", { cls: "ads-prow" }, status, reset), box, why.textContent ? why : null);

  const warn = {};
  for (const w of d.warnings || []) (warn[w.shot] = warn[w.shot] || []).push(w);
  const total = Object.values(p.shots).reduce((a, s) => a + Number(s.length_s || 0), 0);
  const right = !p.scenes.length
    ? h("section", { cls: "ads-story-plan" }, empty("story", "Start with the script", "Paste or type a script on the left, then Plan shots. It becomes scenes and shots, with the places and people each scene needs.", null))
    : h("section", { cls: "ads-story-plan", "aria-label": "Scenes and shots" },
      h("div", { cls: "ads-pagehead", style: { marginBottom: "12px" } }, h("div", { cls: "grow" }, h("h2", { cls: "t-section" }, "Scenes and shots"),
        h("p", { cls: "t-meta" }, `${p.scenes.length} scene${p.scenes.length === 1 ? "" : "s"} · ${Object.keys(p.shots).length} shot${Object.keys(p.shots).length === 1 ? "" : "s"} · ${seconds(total)}${(d.warnings || []).length ? ` · ${d.warnings.length} to look at` : ""}`)),
        h("div", { style: { display: "grid", gap: "4px", justifyItems: "end" } }, h("div", { cls: "ads-prow" },
          // shown while a job is working even if the cloud model was changed since: it is the way to see the job and to stop it
          cloud || d.local_model || (d.directing && d.directing.status === "running") ? ctx.jobButton("directing", btn(directLabel(d.directing), { icon: "pen", disabled: busyAI && d.directing?.status !== "running",
            title: `${cloud ? cloud.name : d.local_model || "The model"} drafts each shot. Review the list before starting. During the job, check progress or stop here.`, onclick: () => directAll(ctx) })) : null,
          btn("Look and places", { icon: "image", title: "The film's look, and the words for each place and each light", onclick: () => wordsDialog(ctx) })),
          (p.text || {}).style ? null : h("span", { cls: "ads-why" }, "No look is set yet."))),
      sequenceView(p.scenes.flatMap(sc => sc.shots.map(id => p.shots[id]))),
      p.scenes.map((sc) => [h("div", { cls: "ads-band" }, h("h3", { cls: "t-card" }, `Scene ${sc.id}`), h("span", { cls: "t-meta ellipsis" }, ctx.where(sc)),
        h("span", { cls: "t-meta count" }, seconds(sc.shots.reduce((a, sid) => a + Number(p.shots[sid].length_s || 0), 0)))),
      // what the scene is for, its turn and its colour (plan section 25, step 7b): the owner's reasons, never in a prompt
      sceneNotesPart(ctx, sc),
      sc.shots.map((sid) => {
        const sh = p.shots[sid], ws = warn[sid] || [];
        return h("button", { cls: "ads-shotrow", type: "button", "aria-current": String(S.sel?.kind === "shot" && S.sel.id === sid),
          "aria-label": `${sid}, ${sh.title || sh.action || "shot"}${ws.length ? `, ${ws.length} to look at` : ""}`, onclick: () => ctx.select("shot", sid) },
          h("span", { cls: "t-mono t-meta" }, sid),
          h("span", { cls: "cuts" }, (sh.cuts || []).length ? sh.cuts.map((c) => h("span", { cls: "cut" }, h("span", { cls: "t-meta t-mono" }, String(c.framing || c.size || "").replace(/\s+/g, " ")), h("span", { cls: "t-body" }, c.action || "")))
            : h("span", { cls: "t-body" }, sh.title || sh.action || "Untitled shot"),
          (sh.lines || []).map((l) => h("span", { cls: "said t-body" }, `${l.speaker}${l.off_screen ? " (V.O.)" : ""}: “${l.text}”`)),
          (sh.narration || []).map((n) => h("span", { cls: "said t-body" }, `Narration: “${n}”`)),
          purposeLine(sh) ? h("span", { cls: "said t-body", "data-part": "shot-why" }, purposeLine(sh)) : null),
          h("span", { cls: "t-meta t-mono" }, seconds(sh.length_s)),
          ws.length ? h("span", { cls: "flag", title: ws.map((w) => w.text).join("\n") }, icon(flagIcon(ws), 16)) : h("span", { cls: "flag" }));  // a dot when it is all advice
      })]));
  return h("div", { cls: "ads-page ads-story" + (animate ? " is-in" : "") }, left, right);
}
