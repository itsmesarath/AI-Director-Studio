// AI Director Studio: Blocking. A shot's still is shown to the engine, not only described: the frame is a rectangle on
// the place's own picture, and each character and thing is set where it stands, at the size it has. The Studio proposes
// a blocking from the shot's first cut and the sizes in the Library; every number is yours to change. A shot without a
// blocking is described in words, as before. Nothing here makes a picture.
//
// The numbers in the boxes are kept in a small model of the dialog's own (blocking_logic.js). The preview is drawn by
// the server from those numbers a moment after they change, on a copy it never saves, so a number can be tried and
// looked at without a save. One preview is on its way at a time. Save the changes is the one write. Numbers that are not saved are never lost without a word:
// Close, Propose again and Remove the blocking ask first, and a dialog closed another way (Esc) opens on them again.
import { h, btn, field, keepPlace } from "./ui.js";
import { sizeTick } from "./picsize.js";
import { toWorking, toBlocking, carryOn, differs, previewUrl, newest, oneAtATime, drawnFrom, previewWord, LOSES } from "./blocking_logic.js";
import { proposalNotes, movedPlace } from "./still_logic.js";

const unsaved = new Map();  // film and shot -> the numbers typed there and not saved, while the page is open

// opts.changed(): told after the blocking was kept, proposed or removed (the still's card is read again: it is made from it).
export function openBlocking(ctx, sh, opts = {}) {
  const { S, post, reload, dialog } = ctx;
  const key = `${S.name}\n${sh.id}`;
  const body = h("div", { cls: "ads-sizes" });
  const why = h("span", { cls: "ads-why grow" });
  // stay: a press beside the dialog is not taken as "close" by the page; it comes here, and asks when numbers would be lost
  const d = dialog(`Blocking of ${sh.id}`, body, [why, btn("Close", { main: true, onclick: () => close() })], { stay: true });
  d.querySelector(".ads-dialog").classList.add("is-wide");
  d.setAttribute("data-keep", "");
  d.addEventListener("mousedown", (e) => { if (e.target === d) close(); });
  d.querySelector(".actions button")?.focus();

  let work = unsaved.get(key) || null;  // the numbers in the boxes, as typed; null until a blocking is shown
  let asking = null;                    // a question about numbers that are not saved, shown in place of the buttons
  let line = null, back = null;
  let shown = null;                     // what the preview on the page, or on its way, is drawn from (blocking_logic.drawnFrom)
  const turn = newest();
  const saved = () => (S.data.project.shots[sh.id] || {}).blocking || null;
  const changed = () => differs(work, saved());
  const say = (text) => { delete why.dataset.preview; why.style.color = ""; why.textContent = text; };
  const fail = (e) => { delete why.dataset.preview; why.textContent = e.message; why.style.color = "var(--warn)"; };
  const forget = () => { work = null; asking = null; unsaved.delete(key); };
  let guessed = [];  // what the last proposal guessed from the words (the server's notes): shown while the dialog is open, never saved
  const send = async (payload, said) => {
    try {
      const r = await post("/ads/api/shot/blocking", { name: S.name, id: sh.id, ...payload });
      guessed = payload.auto ? proposalNotes(r) : [];
      forget(); await reload(); draw(); say(said);
      opts.changed?.();
    }
    catch (e) { fail(e); }
  };
  // Something that would lose numbers that are not saved asks first; with nothing to lose it goes straight on.
  const askFirst = (what, go) => { if (!changed()) return go(); asking = { ...LOSES[what], go }; draw(); };
  const close = () => askFirst("close", () => { forget(); queue.stop(); d.remove(); });

  // The preview, from the server: the saved blocking's picture, or the numbers in the boxes drawn on a copy that is not
  // saved. One picture element for as long as the dialog is open, and one request on its way at a time: a number box
  // reports a change on every step of its arrows, so changes are gathered (blocking_logic.oneAtATime) and the next
  // preview is asked for when the one before has come back, from the numbers as they are then.
  const pic = h("img", { cls: "preview", alt: `The blocking of ${sh.id}: the framed place with each figure where its box is` });
  const ask = () => {
    const from = saved() ? drawnFrom(work, saved()) : null;
    if (!from || from === shown) return queue.back();  // no blocking to draw, or this is the picture that is there already
    const k = turn.next(), url = previewUrl(S.name, sh.id, changed() ? toBlocking(work) : null, Date.now());
    shown = from;
    pic.style.opacity = "0.6";
    const came = () => { if (!turn.is(k)) return false; pic.style.opacity = ""; return true; };  // an answer nobody waits for any more is dropped
    pic.onload = () => { if (!came()) return; if (why.dataset.preview) say(""); queue.back(); };
    pic.onerror = async () => {
      // the picture did not come: the same address is asked for its sentence (numbers out of range are refused as on saving)
      let said = "The preview could not be drawn.";
      try { await ctx.get(url); } catch (e) { if (!e.bare) said += " " + e.message; }
      if (!came()) return;
      fail(new Error(said));
      why.dataset.preview = "1";
      queue.back();
    };
    pic.setAttribute("src", url);
  };
  const queue = oneAtATime(ask);
  // Every key goes into the model, so nothing typed is lost to a redraw. The preview is asked for a moment after the
  // box reports a change (it is left, Enter, a step of its arrows), and never while another is on its way.
  const note = () => {
    if (changed()) unsaved.set(key, work); else unsaved.delete(key);
    if (line) line.textContent = previewWord(changed());
    if (back) back.style.display = changed() ? "" : "none";
  };
  const box = (label, at, k, lo, hi) => h("input", { type: "number", min: String(lo), max: String(hi), step: "0.1", value: at[k], "aria-label": label,
    oninput: (e) => { at[k] = e.target.value; note(); }, onchange: () => queue.soon() });

  function draw() {
    const b = saved();
    const kids = [h("p", { cls: "t-body dim" }, "The engine lays every picture it is given over the frame. So the frame is cut from the place's own picture, and each character and thing is set where it stands, at the size it has from the Library's sizes. The words then only say what happens.")];
    const moved = movedPlace(S.data.project, sh.id);  // the place is a view made by Move the camera: its sizes are not for a camera at standing height
    if (moved) kids.push(h("p", { cls: "t-meta", "data-part": "moved", style: { color: "var(--warn)" } }, moved));
    // the tick reloads the film and draws again: the numbers in the boxes are in `work`, so they stay
    const size = sizeTick(ctx, (err, said) => { if (err) return fail(err); draw(); say(said); });
    if (!b) {
      forget(); line = back = null; shown = null;
      const propose = btn("Propose the blocking", { main: true, onclick: () => send({ auto: true }, "Proposed from the first cut and the sizes. Check it against the picture.") });
      kids.push(h("p", { cls: "t-body" }, "This shot has no blocking: its still is made from a description in words."),
        // opened from the still's card (Block this shot): the press below is what keeps a proposal, nothing before it
        opts.fromStill ? h("p", { cls: "t-meta" }, "Propose the blocking keeps the Studio's proposal for this shot, with its preview. Change any number and save it, or remove the blocking to go back to words.") : null,
        h("div", { cls: "ads-prow" }, propose), size);
      body.replaceChildren(...kids);
      if (opts.fromStill) propose.focus();
      return;
    }
    work = carryOn(work, b);
    const rows = [], names = S.data.names || {};
    const frame = work.frame ? [box("Frame: left edge, per cent of the place's picture", work.frame, "x", 0, 100), box("Frame: top edge, per cent", work.frame, "y", 0, 100), box("Frame: width, per cent", work.frame, "w", 10, 100)] : null;
    for (const [id, v] of Object.entries(work.boxes)) {
      const who = names[id] || id;
      rows.push(h("div", { cls: "row" }, h("span", { cls: "t-body ellipsis" }, who + (v.guess ? " (guessed size)" : "")),
        h("label", { cls: "ads-field" }, box(`${who}: across, per cent of the frame`, v, "x", -50, 150)), h("label", { cls: "ads-field" }, box(`${who}: lower edge, per cent down the frame`, v, "y", -50, 900)),
        h("label", { cls: "ads-field" }, box(`${who}: height, per cent of the frame`, v, "h", 0.05, 900))));
    }
    line = h("p", { cls: "t-meta" }, previewWord(changed()));
    back = btn("Back to the saved numbers", { quiet: true, title: "Put the saved numbers back in the boxes", onclick: () => { forget(); draw(); say("The saved numbers are back in the boxes."); } });
    note();  // numbers kept from an earlier look that no longer fit this blocking are let go here
    const keep = btn("Keep editing", { main: true, onclick: () => { asking = null; draw(); } });
    kids.push(
      h("div", { cls: "ads-blocking" },
        pic,
        h("div", { style: { display: "grid", gap: "12px", alignContent: "start", minWidth: 0 } },
          frame ? field("The frame, on the place's picture (per cent): left, top, width", h("div", { cls: "ads-blockrow" }, frame), "The crop is the film's shape, so the height follows the width.")
            : h("p", { cls: "t-meta" }, "A close frame has no place picture: the place and its light are in the words."),
          h("p", { cls: "t-meta" }, "Each one in the frame (per cent of the frame): across, lower edge, height"),
          h("div", { cls: "ads-sizerows is-boxes" }, rows),
          h("p", { cls: "t-meta dimmer" }, "A height over 100 means the frame cuts the figure off: 160 is a figure seen from the waist up."),
          // whoever is far larger than the frame has no box: no picture of them goes in, and the words bring them in
          (b.out || []).filter((id) => !b.boxes[id]).map((id) => h("p", { cls: "t-meta" }, `${names[id] || id} is far larger than this frame, so no picture of ${names[id] || id} goes in: only the words bring them in.`)),
          guessed.length ? h("div", { "data-part": "guessed", role: "group", "aria-label": "What the proposal guessed" }, guessed.map((n) => h("p", { cls: "t-meta", style: { color: "var(--warn)" } }, n))) : null,
          line)),
      asking
        ? h("div", { cls: "ads-prow", role: "group", "aria-label": "Numbers that are not saved" }, h("p", { cls: "t-body", style: { flex: "1 1 260px", minWidth: 0 } }, asking.text), keep,
          btn(asking.yes, { onclick: () => { const go = asking.go; asking = null; go(); } }))
        : h("div", { cls: "ads-prow" }, btn("Save the changes", { main: true, onclick: () => send({ blocking: toBlocking(work) }, "Saved. The next still of this shot is made from it.") }),
          btn("Propose again", { title: "Propose from the first cut and the sizes again, in place of these numbers", onclick: () => askFirst("propose", () => send({ auto: true }, "Proposed again.")) }),
          btn("Remove the blocking", { quiet: true, title: "The still goes back to being made from a description in words", onclick: () => askFirst("remove", () => send({}, "Removed. The still is described in words again.")) }),
          back),
      size);
    keepPlace(body, [""], () => body.replaceChildren(...kids));  // the box you are in keeps the focus and what you have typed in it
    if (asking) keep.focus();
    queue.now();  // asks only when the picture that is there is not of these numbers
  }
  draw();
  if (work && changed()) say("The numbers you typed here earlier and did not save are back in the boxes.");
}
