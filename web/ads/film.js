// AI Director Studio: changing a film after something is made for it. Four dialogs:
//   Add a shot (the Board), Who is in it (a shot's inspector), Make a copy (the projects list), and
//   Bring this film up to date (a note when a film an earlier Studio planned is opened; also in the menu).
// Each writes words or copies files. None makes a picture, starts a run or sends a paid request, and nothing that
// was made is removed: a still or a clip that no longer stands is kept and reads Needs redoing.
import { h, icon, btn, field } from "./ui.js";
import { whoHelp } from "./craft_logic.js";
import { select } from "./library.js";
import { afterChoices, afterDefault, whoRows, whoToSend, keptWith, whoWord, nameProblem, copyName, copyWord,
  upgradeNote, upgradeTicks, upgradeChoices, tickShots, allTicked, shotWord, readFrom, sameWord, redoWord, doneWord, upgradeLead, BOX_KEPT } from "./film_logic.js";

const SIZES = [["EWS", "Extreme wide"], ["WS", "Wide"], ["MWS", "Medium wide"], ["MS", "Medium"], ["MCU", "Medium close-up"], ["CU", "Close-up"], ["ECU", "Extreme close-up"]];
const two = { display: "grid", gridTemplateColumns: "minmax(0, 1fr) minmax(0, 1fr)", gap: "12px", alignItems: "start" };
const fail = (why, e) => { why.textContent = e.message; why.style.color = "var(--warn)"; };
const tick = (box, words, more) => h("label", { cls: "ads-tick" }, box, h("span", { cls: "t-body" }, words, more ? h("span", { cls: "t-meta", style: { display: "block" } }, more) : null));

// ---------------------------------------------------------------- Add a shot
// A new shot after one that is there (the selected shot, or the one chosen in the list: the last shot of a scene puts
// it at that scene's end). It takes that shot's place and light and has one cut; who is in it is said afterwards.
export function addShot(ctx, asked) {
  const { S, post, reload, toast, dialog } = ctx, p = S.data.project;
  const choices = afterChoices(p);
  if (!choices.length) return toast("Plan the story first: a new shot goes after one that is there.");
  let after = afterDefault(p, S.sel, asked), size = "MS";
  const what = h("textarea", { rows: 3, maxlength: 400, placeholder: "Mili stops at the gate and looks back", "aria-label": "What happens in the new shot" });
  const length = h("input", { type: "number", min: 3, max: 15, step: 0.5, value: 5, "aria-label": "Length of the new shot in seconds" });
  const camera = h("input", { value: "static", maxlength: 120, "aria-label": "Camera in the new shot" });
  const why = h("span", { cls: "ads-why grow" }, "The shot is added to the plan. Nothing is made.");
  const go = btn("Add the shot", { main: true, onclick: async () => {
    go.disabled = true;
    let r;
    try { r = await post("/ads/api/shot/insert", { name: S.name, after, fields: { action: what.value, size, length_s: Number(length.value), camera: camera.value } }); }
    catch (e) { go.disabled = false; return fail(why, e); }  // refused: the dialog stays, with what was typed
    d.remove(); S.sel = { kind: "shot", id: r.shot }; S.insp = true; S.filter = "all";
    await reload();
    toast(`${r.shot} was added after ${r.after}. Nobody is in it yet: press Who is in it.`);
    if (r.note) toast(r.note, "info", ["Look", () => ctx.goTo({ kind: "clip", id: r.carried })]);  // the shot after it carried on from the one before: said, not changed
  } });
  const d = dialog("Add a shot", h("div", { cls: "ads-words ads-scroll" },
    field("After which shot", select(null, choices, after, (v) => { after = v; }, "After which shot"), "The new shot is in the same scene, with the same place and light. Every other shot stays as it is."),
    field("What happens", what, "One sentence. It is the shot's one cut: add cuts, spoken lines and sound afterwards with Edit the shot."),
    h("div", { style: two }, field("Framing", select(null, SIZES, size, (v) => { size = v; }, "Framing of the new shot")), field("Length, seconds", length)),
    field("Camera", camera)),
  [why, btn("Cancel", { quiet: true, onclick: () => d.remove() }), go]);
  return d;
}

// ---------------------------------------------------------------- Who is in it
// The people and things in a shot (its place stays), and which of them are in view when the shot starts. Whoever
// comes in later is left out of the still, and the clip says when they come into view. A box they have in the shot's
// blocking is kept (the server sets it aside) and is not used for the still.
export function whoIsIn(ctx, sh) {
  const { S, post, reload, toast, dialog } = ctx, view = S.data;
  const rows = whoRows(view, sh);
  const force = h("input", { type: "checkbox", "aria-label": "Take them out all the same", onchange: () => paint() });
  const forced = tick(force, "Take them out all the same", "The kept take stays where it is and reads Needs redoing.");
  const why = h("span", { cls: "ads-why grow" });
  const save = btn("Save who is in it", { main: true, onclick: async () => {
    save.disabled = true;
    let r;
    try { r = await post("/ads/api/shot/uses", { name: S.name, id: sh.id, ...whoToSend(sh, rows), force: force.checked }); }
    catch (e) { fail(why, e); return paint(true); }  // refused: the dialog stays, with its ticks
    d.remove();
    await reload();
    toast(`${sh.id}: who is in it is saved. Stills and clips made from now on use it.`);
    for (const n of r.notes || []) toast(n, "info", ["Look", () => ctx.goTo({ kind: "still", id: sh.id })]);
  } });
  function paint(keep) {
    const held = keptWith(view, sh, rows);
    forced.hidden = !held.length;
    if (!held.length) force.checked = false;
    if (!keep) { why.textContent = whoWord(sh, rows, held); why.style.color = held.length ? "var(--warn)" : ""; }
    save.disabled = !!held.length && !force.checked;
  }
  const row = (r) => {
    const inView = h("input", { type: "checkbox", checked: r.inView, disabled: !r.inShot, "aria-label": `${r.name} is in view when the shot starts`, onchange: () => { r.inView = inView.checked; paint(); } });
    const inShot = h("input", { type: "checkbox", checked: r.inShot, "aria-label": `${r.name} is in the shot`,
      onchange: () => { r.inShot = inShot.checked; r.inView = r.inShot; inView.checked = r.inView; inView.disabled = !r.inShot; paint(); } });
    return h("div", { style: two }, tick(inShot, r.name), h("label", { cls: "ads-tick" }, inView, h("span", { cls: "t-meta" }, "In view when the shot starts")));
  };
  const part = (kind, title) => { const of = rows.filter((r) => r.kind === kind); return of.length ? [h("p", { cls: "t-meta" }, title), of.map(row)] : null; };
  const d = dialog(`Who is in ${sh.id}`, h("div", { cls: "ads-words ads-scroll" },
    h("p", { cls: "t-body dim" }, "Tick the people and things in this shot. The place stays. Whoever is not in view when the shot starts comes in later: they are left out of the still, and the clip says when they come into view. " + BOX_KEPT),
    rows.length ? [part("person", "People"), part("object", "Things"), whoHelp(sh, (view.states || {}).starts?.[sh.id]) ? h("p", { cls: "t-meta dimmer", "data-part": "who-help" }, whoHelp(sh, (view.states || {}).starts?.[sh.id])) : null] : h("p", { cls: "t-body" }, "The Library has no people or things yet. Add them in the Library first."),
    forced),
  [why, btn("Cancel", { quiet: true, onclick: () => d.remove() }), save]);
  paint();
  return d;
}

// ---------------------------------------------------------------- Make a copy
// A copy of a film under a new name, to try a change on. The original is only read. From the projects list.
export function copyProject(ctx) {
  const { S, post, toast, dialog } = ctx;
  const all = S.projects || [], can = all.filter((p) => !p.error), taken = all.map((p) => p.name);
  if (!can.length) return toast("There is no project to copy yet.");
  let from = can[0].name;
  const name = h("input", { value: copyName(from, taken), maxlength: 64, "aria-label": "Name for the copy" });
  const why = h("span", { cls: "ads-why grow" }, "The original is only read. Previews and dated backups are not copied.");
  const go = btn("Make the copy", { main: true, onclick: async () => {
    const bad = nameProblem(name.value, taken);
    if (bad) return fail(why, { message: bad });
    go.disabled = true; why.style.color = ""; why.textContent = "Copying. A film with many clips takes a minute.";
    let r;
    try { r = (await post("/ads/api/project/copy", { name: from, new_name: name.value })).copy; }
    catch (e) { go.disabled = false; return fail(why, e); }
    d.remove();
    await ctx.go("projects");
    toast(copyWord(r), "info", ["Open it", () => ctx.openProject(r.name)]);
  } });
  const d = dialog("Make a copy", h("div", { style: { display: "grid", gap: "16px" } },
    field("Which project", select(null, can.map((p) => [p.name, p.title && p.title !== p.name ? `${p.title} (${p.name})` : p.name]), from, (v) => { from = v; name.value = copyName(v, taken); }, "Which project to copy")),
    field("Name for the copy", name, "Letters, numbers, spaces, - and _. It becomes the folder name. Try a change on the copy: the film itself stays as it is.")),
  [why, btn("Cancel", { quiet: true, onclick: () => d.remove() }), go]);
  return d;
}

// ---------------------------------------------------------------- Bring this film up to date
// Said once when a film an earlier Studio planned is opened; the list and the press are in the dialog. A film this
// Studio planned can lack the same things (a plan made by rules lists nobody as in view): it has the menu entry and the
// dialog, and neither says an earlier Studio planned it.
export function filmOpened(ctx) {
  const note = upgradeNote(ctx.S.data && ctx.S.data.upgrade);
  if (note) ctx.toast(note, "info", ["Look", () => openUpgrade(ctx)]);
}

export async function openUpgrade(ctx) {
  const { S, get, post, reload, toast, dialog } = ctx, name = S.name;
  let prop;
  try { prop = (await get("/ads/api/project/upgrade?name=" + encodeURIComponent(name))).proposal; } catch (e) { return toast(e.message, "bad"); }
  if (S.name !== name || S.view !== "app") return null;  // the film was left while the list was being read
  if (!prop.count) return toast("This film is up to date: every shot says who is in view when it starts, and everyone and everything has a size.");
  const ticks = upgradeTicks(prop), names = { ...(S.data.names || {}), ...(prop.names || {}) };
  const why = h("span", { cls: "ads-why grow" }, "Words only: nothing is made, and nothing made is removed.");
  const redo = h("p", { cls: "t-meta", style: { color: "var(--warn)" } });
  const boxes = {};  // each changing shot's tick box, by shot
  const all = btn("Tick all of these", { quiet: true, title: "Every shot on this list takes the shorter list read from its words. Only where those named do come in later.", onclick: () => {
    tickShots(prop, ticks, !allTicked(prop, ticks));
    for (const [sid, box] of Object.entries(boxes)) box.checked = ticks.shots[sid];
    paint();
  } });
  const paint = () => { const w = redoWord(prop.redo.filter((sid) => ticks.shots[sid]), (prop.redo_clips || []).filter((sid) => ticks.shots[sid])); redo.textContent = w; redo.hidden = !w;
    all.querySelector(".ellipsis").textContent = allTicked(prop, ticks) ? "Untick all of these" : "Tick all of these"; };
  const send = async (choices, busy) => {
    busy.disabled = true;
    let done;
    try { done = (await post("/ads/api/project/upgrade", { name, choices })).done; }
    catch (e) { busy.disabled = false; return fail(why, e); }
    d.remove();
    await reload();
    toast(doneWord(done), "info", done.backup && !done.left ? ["Got it", () => {}] : null);  // it names where the film as it was is kept: it stays until it is read
  };
  const leave = btn("Leave it as it is", { quiet: true, title: "Nothing is changed, and this film is not offered again when it is opened. It stays in the menu.", onclick: () => send({ leave: true }, leave) });
  const go = btn("Bring it up to date", { main: true, onclick: () => send(upgradeChoices(prop, ticks), go) });
  const changing = prop.shots.filter((s) => s.changes), same = prop.shots.filter((s) => !s.changes);
  const shots = prop.shots.length ? [h("p", { cls: "t-meta" }, `Who is in view when each shot starts (${prop.shots.length} ${prop.shots.length === 1 ? "shot" : "shots"})`),
    h("p", { cls: "t-body dim" }, "A still is the shot's first frame. Whoever comes in later is left out of it, and the clip says when they come into view. " + BOX_KEPT + " Nothing is ticked: one press keeps everyone in view in every shot, as now, and nothing that is made changes."),
    changing.length ? [h("p", { cls: "t-body" }, `In ${changing.length === 1 ? "this shot" : "these " + changing.length + " shots"} the words for the first moment name fewer people and things than the shot has. `
      + "The Studio reads names only: it cannot tell \"Anjana holding the baby\" from a shot the baby is not in. Tick a shot only where those named do come in later."),
      changing.length > 1 ? h("div", {}, all) : null,
      changing.map((s) => { const box = boxes[s.id] = h("input", { type: "checkbox", checked: ticks.shots[s.id], "aria-label": `${s.id}: take the list its first cut gives`, onchange: () => { ticks.shots[s.id] = box.checked; paint(); } });
        return tick(box, `${s.id}. ${shotWord(s, names)}`, readFrom(s)); })] : null,
    same.length ? h("p", { cls: "t-meta" }, sameWord(same, changing.length > 0)) : null,
    redo] : null;
  const sheets = prop.sheets.length ? [h("p", { cls: "t-meta" }, "People that read as a group"),
    h("p", { cls: "t-body dim" }, "A reference picture is framed as one standing figure unless a line says otherwise, so a crowd or a swarm can come back as one person. Tick one to give it the line; change the words to fit."),
    prop.sheets.map((g) => { const line = h("input", { value: ticks.lines[g.id], maxlength: 200, "aria-label": `How the reference picture shows ${g.name}`, oninput: () => { ticks.lines[g.id] = line.value; } });
      const box = h("input", { type: "checkbox", "aria-label": `Give ${g.name} this line`, onchange: () => { ticks.sheets[g.id] = box.checked; } });
      return h("div", { style: { display: "grid", gap: "6px" } }, tick(box, g.name, `Its words say "${g.word}".`), h("label", { cls: "ads-field" }, line)); })] : null;
  const z = prop.sizes, guessed = z.guesses.filter((g) => !g.locked);
  const useGuesses = guessed.length === 1 ? "Use this guess as the size" : `Use these ${guessed.length} guesses as the sizes`;
  const sizeBox = h("input", { type: "checkbox", "aria-label": useGuesses, onchange: () => { ticks.sizes = sizeBox.checked; } });
  const sizes = z.count ? [h("p", { cls: "t-meta" }, `Sizes (${z.count} with none)`),
    h("p", { cls: "t-body dim" }, "Without a size nothing tells a picture that a lamp is smaller than the child who carries it. The Studio guesses from each description; a guess is not used until you accept it."),
    guessed.length ? h("ul", { cls: "ads-list" }, guessed.map((g) => h("li", {}, icon("dot", 16), h("span", {}, `${g.name}: about ${g.word}`)))) : null,
    guessed.length ? tick(sizeBox, useGuesses, "Check each one afterwards in Library, Sizes.") : null,
    z.count > guessed.length ? h("p", { cls: "t-meta" }, `${z.count - guessed.length === 1 ? "One has" : z.count - guessed.length + " have"} no guess to accept here (no guess could be made, or the item is locked): set ${z.count - guessed.length === 1 ? "it" : "them"} in Library, Sizes.`) : null] : null;
  const d = dialog("Bring this film up to date", h("div", { cls: "ads-words ads-scroll" },
    h("p", { cls: "t-body" }, upgradeLead(prop)),
    shots, sheets, sizes),
  [why, leave, go]);
  d.querySelector(".ads-dialog").classList.add("is-wide");
  paint();
  return d;
}
