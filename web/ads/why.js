// AI Director Studio: Scene notes (plan section 25, step 7b). What a scene is for, the turn and its colour, written in
// Story or on the Board, kept at once by POST scene/why. They change no prompt; Direct and Plan with AI read them as the
// reasons to direct by. A shot's own "Why this shot" is in Edit the shot and is saved with the shot.
import { h, btn, field } from "./ui.js";
import { countLine } from "./editshot_logic.js";
import { WHY_HOLDS, SCENE_KEYS, WHY_LABEL, WHY_HELP, WHY_NEVER, SCENE_NOTES, SCENE_NOTES_TITLE, sceneRows, sceneFields, savedWord } from "./why_logic.js";

// A box for one why: no maxlength (a paste is never cut short in silence); the count says it and Save refuses over 200.
export function whyBox(key, value, label) {
  const input = h("input", { value: value || "", "aria-label": label || WHY_LABEL[key], "data-why": key });
  const count = h("span", { "data-part": `${key}-count` });
  const paint = () => { const c = countLine(input.value, WHY_HOLDS); count.textContent = c.text; count.style.color = c.over ? "var(--warn)" : ""; };
  input.addEventListener("input", paint);
  paint();
  return { input, count, help: h("span", {}, `${WHY_HELP[key]} `, count) };
}

export function sceneNotesDialog(ctx, sc) {
  const { S, post, reload, toast, dialog } = ctx;
  const boxes = Object.fromEntries(SCENE_KEYS.map((k) => [k, whyBox(k, sc[k], `${WHY_LABEL[k]}, scene ${sc.id}`)]));
  const why = h("span", { cls: "ads-why grow" }, WHY_NEVER);
  let busy = false;
  const save = btn("Save the notes", { main: true, onclick: async () => {
    if (busy) return;
    busy = true; save.disabled = true;
    try {
      await post("/ads/api/scene/why", { name: S.name, scene: sc.id, fields: sceneFields(Object.fromEntries(SCENE_KEYS.map((k) => [k, boxes[k].input.value]))) });
      d.remove(); await reload(); toast(savedWord(sc.id));
    } catch (e) { why.textContent = e.message; why.style.color = "var(--warn)"; busy = false; save.disabled = false; }
  } });
  const d = dialog(`Scene ${sc.id}: notes`, h("div", { cls: "ads-words ads-scroll", "data-part": "scene-notes" },
    SCENE_KEYS.map((k) => field(WHY_LABEL[k], boxes[k].input, boxes[k].help))),
  [why, btn("Cancel", { quiet: true, onclick: () => d.remove() }), save]);
  return d;
}

// The scene's notes under its band, as Story shows them: each said note, and the press that opens them.
export function sceneNotesPart(ctx, sc) {
  const rows = sceneRows(sc);
  return h("div", { cls: "ads-scenewhy", "data-part": "scene-why", "data-scene": sc.id },
    rows.length ? h("div", { cls: "ads-kv" }, rows.map(([k, t]) => [h("span", { cls: "t-meta" }, k), h("span", { cls: "t-body" }, t)])) : null,
    h("div", {}, btn(SCENE_NOTES, { quiet: true, icon: "pen", title: SCENE_NOTES_TITLE, label: `${SCENE_NOTES} for scene ${sc.id}`, onclick: () => sceneNotesDialog(ctx, sc) })));
}
